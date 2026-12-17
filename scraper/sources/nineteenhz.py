"""19hz.info Bay Area electronic music listings (static HTML table)."""
import html as htmlmod
import re
import sys

from ..http import fetch
from ..model import make_event, parse_price_text

URL = "https://19hz.info/eventlisting_BayArea.php"
ROW = re.compile(r"<tr>(.*?)</tr>", re.S)
CELL = re.compile(r"<td[^>]*>(.*?)(?=<td|</tr>|$)", re.S)
TAG = re.compile(r"<[^>]+>")


def _text(s):
    return htmlmod.unescape(TAG.sub(" ", s)).strip()


def _time(s):
    m = re.search(r"\((\d{1,2})(?::(\d\d))?\s*(am|pm)", s, re.I)
    if not m:
        return None
    h = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "pm" else 0)
    return f"{h:02d}:{m.group(2) or '00'}"


def collect():
    page = fetch(URL)
    events = []
    for row in ROW.findall(page):
        if "2026/12/31" not in row:
            continue
        cells = CELL.findall(row)
        if len(cells) < 4:
            continue
        link = re.search(r"href='([^']+)'", cells[1])
        title_venue = _text(cells[1])
        m = re.match(r"(.*)\s@\s(.*?)\s*\(([^)]+)\)\s*$", title_venue)
        if not m:
            continue
        title, venue, city = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
        price_age = _text(cells[3])
        price = price_age.split("|")[0].strip()
        mn, mx, free = parse_price_text(price)
        if price.endswith("+") and mx == mn:
            mx = None
        t = _time(_text(cells[0])) or "21:00"
        url = link.group(1) if link else URL
        events.append(make_event(
            source="19hz", source_id=re.sub(r"\W+", "-", f"{venue}-{title}".lower())[:80],
            title=title, url=url, venue_name=venue, city=city,
            start=f"2026-12-31T{t}", price_min=mn, price_max=mx, price_text=price or None,
            is_free=free, status="unknown",
            genres=[g.strip() for g in _text(cells[2]).split(",") if g.strip()],
            # 19hz prices like "$20 pre / $30 door" list a door price, but say nothing about whether the door
            # opens once presale sells out, so they never mark an event as having door tickets.
            extra={"door": False,
                   "age": price_age.split("|")[1].strip() if "|" in price_age else None,
                   "organizer": _text(cells[4]) if len(cells) > 4 else None}))
    print(f"  19hz: {len(events)} events", file=sys.stderr)
    return events
