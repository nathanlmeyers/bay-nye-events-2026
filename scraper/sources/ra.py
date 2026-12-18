"""Resident Advisor GraphQL: SF/Oakland area listings for Dec 31 + per-event ticket tiers."""
import sys

from ..http import fetch_json
from ..model import door_evidence, make_event, parse_price_text

GQL = "https://ra.co/graphql"
HDR = {"Referer": "https://ra.co/events/us/sanfrancisco", "Origin": "https://ra.co"}
AREA = 218  # "San Francisco/Oakland"

LIST_Q = """query Q($filters: FilterInputDtoInput, $pageSize: Int, $page: Int) {
  eventListings(filters: $filters, pageSize: $pageSize, page: $page) {
    totalResults
    data { event { id title date startTime endTime contentUrl cost attending isTicketed flyerFront
      genres { name }
      venue { name address area { name } location { latitude longitude } } } } } }"""

TICKETS_Q = """query T($id: ID!) { event(id: $id) { content
  tickets(queryType: AVAILABLE) { title priceRetail validType isAddOn onSaleFrom } } }"""


def _tickets(eid):
    """Returns (tickets, content text)."""
    try:
        ev = fetch_json(GQL, data={"query": TICKETS_Q, "variables": {"id": eid}}, headers=HDR)["data"]["event"]
        return ev.get("tickets") or [], ev.get("content") or ""
    except Exception as e:  # noqa: BLE001
        print(f"  ra tickets {eid}: {e}", file=sys.stderr)
        return [], ""


def collect():
    rows, page = [], 1
    while True:
        res = fetch_json(GQL, headers=HDR, data={"query": LIST_Q, "variables": {
            "filters": {"areas": {"eq": AREA},
                        "listingDate": {"gte": "2026-12-31T00:00:00.000Z", "lte": "2026-12-31T23:59:59.000Z"}},
            "pageSize": 100, "page": page}})["data"]["eventListings"]
        rows += [d["event"] for d in res["data"]]
        if len(rows) >= res["totalResults"] or not res["data"]:
            break
        page += 1
    seen, events = set(), []
    for e in rows:
        if e["id"] in seen or not (e.get("date") or "").startswith("2026-12-31"):
            continue
        seen.add(e["id"])
        v = e.get("venue") or {}
        loc = v.get("location") or {}
        mn, mx, free = parse_price_text(e.get("cost"))
        status = "unknown"
        # The description is read for every event: door-only nights say so there and sell nothing on RA.
        tix, content = _tickets(e["id"])
        if e.get("isTicketed"):
            tix = [t for t in tix if not t.get("isAddOn")]
            if tix:
                valid = [t for t in tix if t.get("validType") == "VALID"]
                prices = [t["priceRetail"] for t in (valid or tix) if t.get("priceRetail") is not None]
                if valid:
                    status = "available"
                elif all(t.get("validType") == "SOLDOUT" for t in tix):
                    status = "sold_out"
                if prices:
                    mn, mx = min(prices), max(prices)
                    free = mx == 0
        ptext = (e.get("cost") or "").strip() or None
        door_quote = door_evidence(content)
        if ptext and not ptext.startswith("$") and mn is not None:
            ptext = f"${ptext}"
        if mn is not None and (not ptext or ptext == "$"):
            ptext = f"${mn:g}" + (f"–${mx:g}" if mx and mx > mn else "")
        events.append(make_event(
            source="ra", source_id=e["id"], title=e["title"], url="https://ra.co" + e["contentUrl"],
            venue_name=v.get("name"), address=v.get("address"), city=None,
            lat=loc.get("latitude"), lng=loc.get("longitude"),
            start=(e.get("startTime") or "")[:16] or "2026-12-31",
            end=(e.get("endTime") or "")[:16] or None,
            price_min=mn, price_max=mx, price_text=ptext, is_free=free, status=status,
            genres=[g["name"] for g in e.get("genres") or []], image=e.get("flyerFront"),
            venue_type="club", extra={"door": bool(door_quote), "door_quote": door_quote,
                   # People who marked "attending" on RA: a rough popularity signal shown in the popup.
                   "ra_attending": e.get("attending") or None}))
    print(f"  ra: {len(events)} events", file=sys.stderr)
    return events
