"""Hand-researched events (venue sites, DICE, Posh, Tixr, ...) from scraper/data/manual_*.json."""
import glob
import hashlib
import json
import os
import re
import sys
import urllib.parse

from ..model import STATUSES, door_evidence, make_event, midnight_signal, parse_price_text

DATA = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
# Rows without a "checked" date were all entered on this day. Set "checked": "YYYY-MM-DD" on a row whenever
# someone re-reads its event page, so the map can show how old a hand-entered price or sold-out flag is.
ENTERED = "2026-12-17"


def collect():
    events = []
    for path in sorted(glob.glob(os.path.join(DATA, "manual_*.json"))):
        try:
            with open(path) as f:
                items = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            print(f"  manual: skipping {path}: {e}", file=sys.stderr)
            continue
        for it in items:
            if not it.get("url") or not it.get("title"):
                continue
            start = it.get("start") or "2026-12-31"
            if not start.startswith("2026-12-31"):
                continue
            mn, mx = it.get("price_min"), it.get("price_max")
            if mn is None and it.get("price_text"):
                mn, mx, _ = parse_price_text(it["price_text"])
            status = it.get("status") if it.get("status") in STATUSES else "unknown"
            src = (it.get("source") or "web").lower().strip()
            # A listed door price is not a promise once the event sells out online, so only a sentence in the
            # notes (or an explicit status) counts.
            door_quote = door_evidence(it.get("notes"))
            events.append(make_event(
                source="manual", source_id=hashlib.sha1(it["url"].encode()).hexdigest()[:12],
                title=it["title"], url=it["url"], venue_name=it.get("venue_name"),
                address=it.get("address"), city=it.get("city"), lat=it.get("lat"), lng=it.get("lng"),
                start=start, end=it.get("end"), price_min=mn, price_max=mx if mx is not None else mn,
                price_text=it.get("price_text"), is_free=bool(it.get("is_free")), status=status,
                venue_type=it.get("venue_type"), genres=it.get("genres") or [],
                extra={"via": src, "notes": it.get("notes") or "",
                       "midnight": bool(it.get("midnight")) or midnight_signal(it.get("title"), it.get("notes")),
                       "door": status in ("sold_out_door", "door_only") or bool(door_quote),
                       "door_quote": door_quote, "age": it.get("age"),
                       "price_note": it.get("price_note"), "note": it.get("note")}))
            events[-1]["links"][0]["source"] = src
            # "also": other pages for the same party. A shared link is what merges this row with a scraped one
            # when the titles are too different to match (a promoter's name on one site, "techno rave" on another).
            for u in it.get("also") or []:
                host = re.sub(r"^www\.", "", urllib.parse.urlsplit(u).netloc)
                events[-1]["links"].append({"source": "eventbrite" if "eventbrite." in host else host, "url": u,
                                            "origin": "manual"})
            events[-1]["checked"] = {"manual": it.get("checked") or ENTERED}
    print(f"  manual: {len(events)} events", file=sys.stderr)
    return events
