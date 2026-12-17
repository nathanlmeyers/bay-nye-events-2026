"""Eventbrite: date-filtered search pages (embedded __SERVER_DATA__) + destination API for price/sold-out."""
import json
import sys

from ..http import fetch, fetch_json
from ..model import door_evidence, make_event, midnight_signal

DATE = "2026-12-31"
# (place slug, query slug, bbox w,s,e,n). bbox keeps results inside each city instead of Eventbrite's
# default ~25-mile radius. Several overlapping queries maximise recall; results are deduped by id.
SF_BBOX = "-122.53,37.70,-122.35,37.84"
OAK_BBOX = "-122.36,37.70,-122.11,37.89"
SEARCHES = [
    ("ca--san-francisco", "events", SF_BBOX),
    ("ca--san-francisco", "new-years-eve", SF_BBOX),
    ("ca--san-francisco", "nightlife--events", SF_BBOX),
    ("ca--san-francisco", "party", SF_BBOX),
    ("ca--oakland", "events", OAK_BBOX),
    ("ca--oakland", "new-years-eve", OAK_BBOX),
    ("ca--oakland", "nightlife--events", OAK_BBOX),
]
MAX_PAGES = 60


def _server_data(html):
    marker = "window.__SERVER_DATA__ = "
    i = html.find(marker)
    if i < 0:
        raise ValueError("no __SERVER_DATA__")
    data, _ = json.JSONDecoder().raw_decode(html[i + len(marker):])
    return data


def _search(place, query, bbox):
    found = {}
    page, page_count = 1, 1
    while page <= min(page_count, MAX_PAGES):
        url = (f"https://www.eventbrite.com/d/{place}/{query}/"
               f"?start_date={DATE}&end_date={DATE}&bbox={bbox.replace(',', '%2C')}&page={page}")
        try:
            ev = _server_data(fetch(url))["search_data"]["events"]
        except Exception as e:  # noqa: BLE001
            print(f"  eventbrite {place}/{query} p{page}: {e}", file=sys.stderr)
            break
        page_count = ev["pagination"]["page_count"]
        for r in (ev.get("results") or []) + (ev.get("promoted_results") or []):
            found[str(r["id"])] = r
        page += 1
    print(f"  eventbrite {place}/{query}: {len(found)} ({page_count} pages)", file=sys.stderr)
    return found


def _details(ids):
    out = {}
    ids = list(ids)
    for i in range(0, len(ids), 50):
        chunk = ",".join(ids[i:i + 50])
        url = ("https://www.eventbrite.com/api/v3/destination/events/"
               f"?event_ids={chunk}&expand=ticket_availability,primary_venue,image&page_size=50")
        try:
            for e in fetch_json(url).get("events", []):
                out[str(e["id"])] = e
        except Exception as e:  # noqa: BLE001
            print(f"  eventbrite details chunk {i}: {e}", file=sys.stderr)
    return out


def _money(m):
    if not m:
        return None
    try:
        return round(int(m["value"]) / 100, 2)
    except (KeyError, TypeError, ValueError):
        return None


def _status(t, urgency):
    msgs = " ".join(m.get("message", "") if isinstance(m, dict) else str(m)
                    for m in (urgency or {}).get("messages", [])).lower()
    cats = [c.lower() for c in (urgency or {}).get("categories", [])]
    if not t:
        return "unknown"
    if t.get("is_sold_out"):
        return "waitlist" if t.get("waitlist_available") else "sold_out"
    if t.get("has_available_tickets") is False:
        return "sold_out"
    if "few_tickets" in cats or "almost full" in msgs or "few tickets" in msgs:
        return "few_left"
    rc, sold = t.get("remaining_capacity"), t.get("quantity_sold") or 0
    if rc is not None and sold and rc / max(rc + sold, 1) < 0.1:
        return "few_left"
    if t.get("is_free"):
        return "free_rsvp"
    return "available"


def _previous_ids():
    """Eventbrite ids we already know: links in the last published build and in the hand-entered rows.

    Search drops events once they sell out and is blocked from some networks, so these are always re-read
    through the API. That is also what keeps a hand-entered Eventbrite listing's price and status current.
    """
    import glob
    import os
    import re
    root = os.path.join(os.path.dirname(__file__), "..", "..")
    pat = re.compile(r"eventbrite\.[a-z.]+/e/(?:[^\s\"']*-)?(\d{9,})")
    ids = set()
    try:
        with open(os.path.join(root, "site", "data", "events.json")) as f:
            for e in json.load(f)["events"]:
                for l in e.get("links", []):
                    ids.update(pat.findall(l.get("url", "")))
    except (OSError, ValueError, KeyError):
        pass
    for path in glob.glob(os.path.join(root, "scraper", "data", "manual_*.json")):
        try:
            with open(path) as f:
                for row in json.load(f):
                    ids.update(pat.findall(f"{row.get('url', '')} {row.get('notes', '')}"))
        except (OSError, ValueError):
            pass
    return sorted(ids)


def collect():
    raw = {}
    for place, query, bbox in SEARCHES:
        raw.update(_search(place, query, bbox))
    raw = {k: v for k, v in raw.items() if v.get("start_date") == DATE and not v.get("is_online_event")}
    if not raw:
        # Search pages blocked (Eventbrite rejects some datacenter IPs). Still refresh price + sold-out for every
        # event we already know about via the batch API, which returns the full event objects.
        ids = _previous_ids()
        print(f"  eventbrite: search blocked; refreshing {len(ids)} known events via API", file=sys.stderr)
        det = _details(ids)
        raw = {k: v for k, v in det.items() if v.get("start_date") == DATE and not v.get("is_online_event")}
        if not raw:
            return []
    else:
        # Known events the search no longer returns (it hides sold-out ones) are still on the map: re-read them.
        missing = [i for i in _previous_ids() if i not in raw]
        back = {k: v for k, v in _details(missing).items()
                if v.get("start_date") == DATE and not v.get("is_online_event")
                and not v.get("is_cancelled") and v.get("status") in (None, "live", "started")}
        print(f"  eventbrite: {len(back)} of {len(missing)} known events not in search results re-read via API",
              file=sys.stderr)
        raw.update(back)
    print(f"  eventbrite: {len(raw)} unique Dec 31 in-person events; fetching ticket info", file=sys.stderr)
    det = _details(raw.keys())
    events = []
    for eid, r in raw.items():
        d = det.get(eid, {})
        v = d.get("primary_venue") or r.get("primary_venue") or {}
        a = v.get("address") or {}
        t = d.get("ticket_availability") or r.get("ticket_availability")
        mn, mx = _money((t or {}).get("minimum_ticket_price")), _money((t or {}).get("maximum_ticket_price"))
        is_free = bool((t or {}).get("is_free"))
        if is_free:
            mn, mx = 0.0, 0.0
        if mn is None:
            ptext = None
        elif mx is not None and mx > mn:
            ptext = f"${mn:g}–${mx:g}"
        else:
            ptext = "Free" if mn == 0 else f"${mn:g}"
        tags = [x.get("display_name") for x in (d.get("tags") or r.get("tags") or []) if x.get("display_name")]
        img = ((d.get("image") or r.get("image") or {}).get("url"))
        door_quote = door_evidence(r.get("full_description"), d.get("summary"), r.get("summary"))
        events.append(make_event(
            source="eventbrite", source_id=eid, title=r.get("name"), url=r.get("url"),
            venue_name=v.get("name"), address=a.get("localized_address_display"), city=a.get("city"),
            lat=a.get("latitude"), lng=a.get("longitude"),
            start=f"{r.get('start_date')}T{r.get('start_time') or '00:00'}",
            end=f"{r.get('end_date')}T{r.get('end_time')}" if r.get("end_date") else None,
            price_min=mn, price_max=mx, price_text=ptext, is_free=is_free,
            status=_status(t, d.get("urgency_signals") or r.get("urgency_signals")),
            genres=[], image=img, tags=tags,
            extra={"summary": (d.get("summary") or r.get("summary") or "")[:300],
                   "organizer": ((d.get("primary_organizer") or {}).get("name")),
                   "door": bool(door_quote), "door_quote": door_quote,
                   "midnight": midnight_signal(r.get("name"), r.get("full_description"), r.get("summary"))},
        ))
    return events
