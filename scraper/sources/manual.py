"""Hand-researched events (venue sites, DICE, Posh, Tixr, ...) from scraper/data/manual_*.json."""
import glob
import hashlib
import json
import os
import sys

from ..model import STATUSES, door_signal, make_event, midnight_signal, parse_price_text

DATA = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")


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
            events.append(make_event(
                source="manual", source_id=hashlib.sha1(it["url"].encode()).hexdigest()[:12],
                title=it["title"], url=it["url"], venue_name=it.get("venue_name"),
                address=it.get("address"), city=it.get("city"), lat=it.get("lat"), lng=it.get("lng"),
                start=start, end=it.get("end"), price_min=mn, price_max=mx if mx is not None else mn,
                price_text=it.get("price_text"), is_free=bool(it.get("is_free")), status=status,
                venue_type=it.get("venue_type"), genres=it.get("genres") or [],
                extra={"via": src, "notes": it.get("notes") or "",
                       "midnight": midnight_signal(it.get("title"), it.get("notes")),
                       "door": status in ("sold_out_door", "door_only") or door_signal(it.get("notes"), it.get("price_text"))}))
            events[-1]["links"][0]["source"] = src
    print(f"  manual: {len(events)} events", file=sys.stderr)
    return events
