"""Run all sources -> normalize -> geocode -> SF/Oakland filter -> scope filter -> dedupe -> site/data.

Usage:  python3 -m scraper.build [--only eventbrite,ra,...] [--offline]
  --offline   skip network sources; re-use events already in site/data/events.json (for UI work)
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import traceback

from . import geo
from .dedupe import dedupe, merge, venue_key
from .scope import classify_venue, in_scope
from .sources import eventbrite, manual, nineteenhz, ra
from .titles import clean_title

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE_DATA = os.path.join(ROOT, "site", "data")
BUILD = os.path.join(ROOT, "build")
OVERRIDES = os.path.join(ROOT, "scraper", "data", "overrides.json")
SOURCES = {"eventbrite": eventbrite, "ra": ra, "19hz": nineteenhz, "manual": manual}
CENTROIDS = [(37.77493, -122.41942), (37.80437, -122.2708), (37.7749295, -122.4194155), (37.8043514, -122.2711639)]
CITY_ALIASES = {"san francisco": "San Francisco", "sf": "San Francisco", "oakland": "Oakland"}


def log(*a):
    print(*a, file=sys.stderr)


def _previous():
    try:
        with open(os.path.join(SITE_DATA, "events.json")) as f:
            return json.load(f)["events"]
    except (OSError, ValueError, KeyError):
        return []


def _reused(ev):
    """A record taken from the last build instead of a source: nothing was re-read, so it keeps that build's dates."""
    ev.setdefault("checked", {s: ev.get("last_checked") for s in ev.get("sources", [])})
    # Merge against fresh records with the names as the sources wrote them; tidy_names() runs again at the end.
    if ev.get("title_original"):
        ev["title"] = ev.pop("title_original")
    if ev["venue"].get("name_original"):
        ev["venue"]["name"] = ev["venue"].pop("name_original")
    if ev.get("last_checked"):
        ev["status_checked"] = ev["last_checked"]
    return ev


def collect(only, now=None):
    """Run each source; if one fails (blocked, site change) fall back to its events from the last build.

    Every record is stamped with when each source was really read (`checked`): this build for live sources, the
    date a person last looked for hand-entered rows, and the earlier build's time for reused rows.
    """
    events, health = [], {}
    prev = _previous()
    now = now or dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    for name, mod in SOURCES.items():
        if only and name not in only:
            continue
        log(f"[{name}]")
        try:
            got = mod.collect()
            if not got and name != "manual":
                raise RuntimeError("0 events returned")
            health[name] = {"ok": True, "count": len(got)}
            for e2 in got:
                e2.setdefault("checked", {name: now})
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            got = [e2 for e2 in prev if name in e2.get("sources", [])]
            for e2 in got:
                e2["stale"] = True
                _reused(e2)
            health[name] = {"ok": False, "error": str(e)[:200], "count": len(got), "reused_previous": True}
        events += got
    return events, health


def _coarse(lat, lng):
    return lat is None or lng is None or (round(lat, 2) == lat and round(lng, 2) == lng)


def _says_city(v):
    text = f"{v.get('city') or ''} {v.get('address') or ''}".lower()
    for alias, city in CITY_ALIASES.items():
        if alias in text:
            return city
    return None


def locate(events):
    """Fill/repair coordinates, then decide the city from the polygons.

    Priority: curated venue table > source coords (if precise & inside a city) > coords of the same venue from
    another source > Census geocode of the street address > Nominatim venue-name lookup (marked approximate).
    """
    with open(os.path.join(ROOT, "scraper", "data", "venues.json")) as f:
        curated = {}
        for v in json.load(f):
            for a in v["aliases"] + [v["name"]]:
                curated[venue_key(a)] = v
    trusted = {}
    for ev in events:
        v = ev["venue"]
        if not _coarse(v["lat"], v["lng"]) and geo.city_for(v["lat"], v["lng"]) and "19hz" not in ev["sources"]:
            trusted.setdefault(venue_key(v["name"]), (v["lat"], v["lng"], v.get("address")))
    for ev in events:
        v = ev["venue"]
        key = venue_key(v["name"])
        if v.get("geo") == "unlisted" and v["lat"] is None and v.get("city") in CITY_ALIASES.values():
            # Reused from an earlier build, which already found it in this city and removed the placeholder pin.
            # There are no coordinates left to test, so looking it up again would only lose the city.
            continue
        v["geo"] = v.get("geo") or "source"  # a reused record keeps how its pin was found (address, borrowed, ...)
        st = re.search(r",\s*([A-Z]{2})\s+\d{5}", v.get("address") or "")
        if (st and st.group(1) != "CA") or FOREIGN_ADDRESS.search(v.get("address") or ""):
            v["city"] = None  # Eventbrite promoted results sometimes carry placeholder SF coords
            continue
        cur = curated.get(key)
        if cur and cur.get("lat"):
            v["lat"], v["lng"], v["geo"] = cur["lat"], cur["lng"], "curated"
            v["address"] = v.get("address") or cur["address"]
            v["type"] = v.get("type") if v.get("type") and ev["sources"] == ["manual"] else cur["type"]
        elif _coarse(v["lat"], v["lng"]) or (not geo.city_for(v["lat"], v["lng"]) and _says_city(v)):
            hint = _says_city(v)
            if v.get("city") and not hint:
                v["city"] = None
                continue  # 19hz covers the whole Bay Area; don't geocode Sacramento etc.
            if (v["name"] or "").strip().lower().split(" (")[0] in ("tba", "tbd", "secret location", "secret castle"):
                v["city"] = None
                continue
            v["lat"] = v["lng"] = None
            if key in trusted:
                v["lat"], v["lng"], addr = trusted[key]
                v["address"] = v.get("address") or addr or ""
                v["geo"] = "borrowed"
            else:
                has_street = bool(re.search(r"\d", v.get("address") or ""))
                ll = geo.geocode(v["name"], v.get("address"), hint or "San Francisco")
                if ll:
                    v["lat"], v["lng"] = ll
                    v["geo"] = "address" if has_street else "approximate"
        v["city"] = geo.city_for(v["lat"], v["lng"])
        if v["lat"] is not None and any(abs(v["lat"] - a) < 1e-4 and abs(v["lng"] - b) < 1e-4 for a, b in CENTROIDS):
            # City-centre placeholder: the organizer hasn't published where to go. Keep the listing (it still links
            # to the event page) but don't draw a pin that looks like an address.
            v["lat"] = v["lng"] = None
            v["geo"] = "unlisted"
    geo.save_cache()


# A Canadian postcode or a country name: some promoters list one show in several cities with SF coordinates.
FOREIGN_ADDRESS = re.compile(r"\b[A-Z]\d[A-Z] ?\d[A-Z]\d\b|\b(Canada|Mexico|United Kingdom|Australia|Québec|Quebec)\b")


def tidy_names(ev):
    """Display clean-up, after merging so dedupe compared the names as the sources wrote them.

    Venue names that came with the address glued on ("ZOE Cocktail Bar, 579 Howard Street, San Francisco, CA, USA")
    lose the address, the title is recased and stripped of repeats (titles.py), and a venue the name alone left as
    "other" is classified again with the event title as a hint (a comedy show, a bar crawl).
    """
    v = ev["venue"]
    name = v.get("name") or ""
    head, _, rest = name.partition(", ")
    if rest and head.count("(") == head.count(")") and re.search(r"\d|\b(CA|USA|San Francisco|Oakland)\b", rest):
        v["name_original"], v["name"] = name, head.strip()
    if (v.get("type") or "other") == "other":
        v["type"] = classify_venue(v["name"], ev["title"])
    cleaned = clean_title(ev["title"], v["name"])
    if cleaned and cleaned != ev["title"]:
        ev["title_original"] = ev["title"]
        ev["title"] = cleaned


def merge_same(events, groups):
    """Fold together listings a person has confirmed are one party (overrides.json "same": [[id, id, ...], ...]).

    For a party listed twice on one ticket site under different titles, which dedupe keeps apart on purpose.
    The first id in each group gives the merged listing its title and main link.
    """
    for group in groups:
        hits = [i for i, ev in enumerate(events) if set(group) & (set(ev.get("merged_ids", [ev["id"]])) | {ev["url"]})]
        if len(hits) < 2:
            continue
        one = events[hits[0]]
        for i in hits[1:]:
            one = merge(one, events[i])
        # The first id in the group names the party: its title and link lead (not a weekly listing for the night).
        lead = next((events[i] for g in group for i in hits if g in {events[i]["id"], events[i]["url"]}), None)
        if lead:
            one["title"], one["url"] = lead["title"], lead["url"]
        # One party, so the pin shows its cheapest ticket on any of the listings.
        prices = [events[i]["price"] for i in hits if events[i]["price"]["min"] is not None]
        if prices:
            one["price"] = dict(min(prices, key=lambda p: p["min"]))
        events[hits[0]] = one
        for i in reversed(hits[1:]):
            del events[i]
    return events


def apply_overrides(events):
    try:
        with open(OVERRIDES) as f:
            ov = json.load(f)
    except FileNotFoundError:
        return events
    events = merge_same(events, ov.get("same", []))
    remove = set(ov.get("remove", []))
    patch = ov.get("patch", {})
    out = []
    for ev in events:
        ids = set(ev.get("merged_ids", [ev["id"]])) | {ev["url"]}
        if ids & remove:
            continue
        for k in sorted(ids & set(patch)):
            fields = dict(patch[k])
            # A status or price written here was read by a person and is not re-read by a build, so it carries
            # the day that person looked ("checked") instead of the scraper's timestamp. See freshness().
            when = fields.pop("checked", None) or manual.ENTERED
            for field, val in fields.items():
                if isinstance(val, dict) and isinstance(ev.get(field), dict):
                    ev[field].update(val)
                else:
                    ev[field] = val
            if "status" in fields:
                ev["status_source"], ev["status_checked"] = "manual", when
            if "price" in fields:
                ev["price_checked"] = min(when, ev.get("price_checked") or when)
        out.append(ev)
    return out


def fix_am_pm(ev):
    """'10:00 -> 02:00 next day' on a NYE party is almost always a PM start the organizer typed as AM."""
    s, e = ev.get("start") or "", ev.get("end") or ""
    if len(s) >= 16 and e.startswith("2027-01-01T") and 1 <= int(s[11:13]) <= 11 and int(e[11:13]) <= 6:
        ev["start"] = f"{s[:11]}{int(s[11:13]) + 12:02d}{s[13:]}"
        ev["extra"]["time_corrected"] = True


NYE_TITLE = re.compile(r"new\s*year|\bnye\b|n\.y\.e|countdown|midnight|2027|año nuevo|ball drop", re.I)


def runs_past_midnight(ev):
    """User requirement: only Dec 31 events that last until midnight or later."""
    start, end = ev.get("start") or "", ev.get("end") or ""
    if not start.startswith("2026-12-31"):
        return False, f"not a Dec 31 start ({start})"
    if len(end) >= 16:
        if end >= "2027-01-01T00:00" or end >= "2026-12-31T23:59":
            return True, "ok"
        if end >= "2026-12-31T23:00" and ev["extra"].get("midnight"):
            ev["extra"]["end_suspect"] = True  # listed end looks like a placeholder; page mentions a midnight toast etc.
            return True, "ok"
        return False, f"ends before midnight ({end[11:16]})"
    # End time not published: keep NYE-branded parties and late starts, which almost always cross midnight.
    ev["extra"]["end_unknown"] = True
    hour = int(start[11:13]) if len(start) >= 16 else None
    if NYE_TITLE.search(ev["title"]) or (hour is not None and hour >= 21):
        return True, "ok"
    if hour is not None and hour >= 20 and ev["venue"].get("type") in ("club", "bar", "concert_venue"):
        return True, "ok"  # a Dec 31 headliner/club night starting 8pm+ plays through the countdown
    return False, "no end time and no sign it runs to midnight"


def freshness(ev):
    """`last_checked` is when the ticket status and price shown for this listing were last really read.

    `refresh` says how that happens: "auto" (re-read by every build), "manual" (a person checked it; a new build
    only re-reads our own notes, so the date does not move until someone looks again) or "stale" (the source could
    not be reached, so the last build's data was reused).

    The date belongs to the record the status came from (`status_checked`, set by a merge, an override or a
    reused build), not to the newest read of any page from that source. A price fixed by hand in overrides.json
    makes the listing "manual" as well, unless its status is older still.
    """
    checked = ev.get("checked") or {}
    src = ev.get("status_source") or ev["id"].split(":")[0]
    when = ev.pop("status_checked", None)
    if not when:
        if src not in checked:
            src = next((s for s in ("eventbrite", "ra", "manual", "19hz") if s in checked), src)
        when = checked.get(src)
    pinned = ev.pop("price_checked", None)
    if pinned and (not when or pinned[:10] <= when[:10]):
        when, src = pinned, "manual"
    ev["last_checked"] = when
    ev["refresh"] = "stale" if ev.get("stale") else "manual" if src == "manual" else "auto"


def price_display(p):
    mn, mx = p.get("min"), p.get("max")
    if p.get("is_free") or (mn == 0 and (mx in (0, None))):
        return "Free"
    if mn is None:
        t = (p.get("text") or "").strip()
        if t and re.search(r"\$|free|cover|rsvp|reserv|door|donation", t, re.I) and len(t) <= 32:
            return t
        return "Price TBA"
    if mn == 0 and mx:
        return f"Free–${mx:,.0f}"
    if mx is not None and mx > mn:
        return f"${mn:,.0f}–${mx:,.0f}"
    return f"${mn:,.0f}" + ("+" if mx is None else "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args()
    only = {s for s in args.only.split(",") if s}
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()

    if args.offline:
        raw, health = _previous(), {"offline": True}
        for ev in raw:
            _reused(ev)
    else:
        raw, health = collect(only, now)
    log(f"collected {len(raw)} raw events")

    locate(raw)
    rejected, kept = [], []
    for ev in raw:
        if not ev["venue"]["city"]:
            rejected.append({**ev, "reject_reason": "outside SF/Oakland or no location"})
            continue
        ok, why = in_scope(ev)
        if not ok:
            rejected.append({**ev, "reject_reason": why})
            continue
        if not ev["venue"].get("type"):
            ev["venue"]["type"] = classify_venue(ev["venue"]["name"], ev["title"])
        kept.append(ev)

    # Merge order: richer sources first so they become the primary record.
    order = {"eventbrite": 0, "ra": 1, "manual": 2, "19hz": 3}
    kept.sort(key=lambda e: min(order.get(s, 9) for s in e["sources"]))
    merged = []
    for ev in apply_overrides(dedupe(kept)):
        fix_am_pm(ev)
        ok, why = runs_past_midnight(ev)
        if not ok:
            rejected.append({**ev, "reject_reason": why})
            continue
        if ev["status"] in ("sold_out", "waitlist") and ev["extra"].get("door"):
            ev["status"] = "sold_out_door"
        merged.append(ev)
    for ev in merged:
        tidy_names(ev)
        ev["price"]["display"] = price_display(ev["price"])
        freshness(ev)
    merged.sort(key=lambda e: (e["venue"]["city"], e["start"] or "", e["title"]))

    os.makedirs(SITE_DATA, exist_ok=True)
    os.makedirs(BUILD, exist_ok=True)
    stats = {
        "total": len(merged),
        "by_city": {c: sum(e["venue"]["city"] == c for e in merged) for c in ("San Francisco", "Oakland")},
        "by_status": {s: sum(e["status"] == s for e in merged) for s in sorted({e["status"] for e in merged})},
        "with_price": sum(e["price"]["min"] is not None for e in merged),
        "by_source": {s: sum(s in e["sources"] for e in merged) for s in SOURCES},
        "by_refresh": {r: sum(e["refresh"] == r for e in merged) for r in ("auto", "manual", "stale")},
        "oldest_manual_check": min((e["last_checked"] for e in merged if e["refresh"] == "manual" and e["last_checked"]),
                                   default=None),
        "unpinned": sum(e["venue"]["lat"] is None for e in merged),
        "by_type": {t: sum(e["venue"]["type"] == t for e in merged) for t in sorted({e["venue"]["type"] for e in merged})},
        "rejected": len(rejected),
    }
    meta = {"last_updated": now, "sources": health, "stats": stats}
    with open(os.path.join(SITE_DATA, "events.json"), "w") as f:
        json.dump({"meta": meta, "events": merged}, f, indent=1, ensure_ascii=False)
    with open(os.path.join(BUILD, "rejected.json"), "w") as f:
        json.dump([{k: r[k] for k in ("id", "title", "url", "start", "reject_reason")} | {"venue": r["venue"]["name"]}
                   for r in rejected], f, indent=1, ensure_ascii=False)
    log(json.dumps(stats, indent=1))


if __name__ == "__main__":
    main()
