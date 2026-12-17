"""Merge the same party listed on several sources (or twice on one)."""
import math
import re
import unicodedata

STOP = {
    "nye", "new", "year", "years", "year's", "eve", "2026", "2027", "26", "27", "san", "francisco", "sf",
    "oakland", "party", "the", "at", "w", "with", "presents", "a", "an", "and", "of", "in", "on", "x",
    "ft", "feat", "featuring", "celebration", "night", "nights", "s", "s", "our", "your", "edition",
    "tickets", "event", "official", "countdown", "bay", "area", "eve!", "nights", "pres",
}
# Higher = preferred as the primary record (has richer ticket info / is the ticket seller).
SOURCE_RANK = {"eventbrite": 5, "ra": 4, "manual": 3, "19hz": 1}


def _norm(s):
    s = re.sub(r"[’'`´]s\b", "", s or "", flags=re.I)  # possessives: "Café's" -> "Café", "Roxy’s" -> "Roxy"
    s = re.sub(r"[’'`´]", "", s)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", s)


def tokens(title):
    return {t for t in _norm(title).split() if t not in STOP and len(t) > 1}


def venue_key(name):
    t = _norm(name)
    t = re.sub(r"\b(the|sf|san francisco|oakland|club|bar|lounge|at|nightclub)\b", " ", t)
    return " ".join(t.split())


def _dist_m(a, b):
    if None in (a["lat"], a["lng"], b["lat"], b["lng"]):
        return None
    dx = (a["lng"] - b["lng"]) * 111320 * math.cos(math.radians(a["lat"]))
    dy = (a["lat"] - b["lat"]) * 110540
    return math.hypot(dx, dy)


def same_venue(a, b):
    va, vb = a["venue"], b["venue"]
    ka, kb = venue_key(va["name"]), venue_key(vb["name"])
    if ka and kb and (ka == kb or (len(min(ka, kb, key=len)) >= 5 and (ka in kb or kb in ka))):
        return True
    d = _dist_m(va, vb)
    return d is not None and d < 60


def similarity(a, b):
    ta, tb = tokens(a["title"]), tokens(b["title"])
    if not ta and not tb:
        return 1.0
    if not ta or not tb:
        return 0.5  # one title is generic ("NYE 2027"): same venue + different source is very likely the same party
    return len(ta & tb) / min(len(ta), len(tb))


def _primary_rank(e):
    src = max(SOURCE_RANK.get(s.split(":")[0], 2) for s in e["sources"])
    return (e["status"] != "unknown", e["price"]["min"] is not None, src)


def merge(a, b):
    """Merge b into a, keeping the richer record as the base."""
    base, other = (a, b) if _primary_rank(a) >= _primary_rank(b) else (b, a)
    out = dict(base)
    out["links"] = base["links"] + [l for l in other["links"] if l["url"] not in {x["url"] for x in base["links"]}]
    out["sources"] = sorted(set(base["sources"]) | set(other["sources"]))
    out["merged_ids"] = base.get("merged_ids", [base["id"]]) + other.get("merged_ids", [other["id"]])
    if out["price"]["min"] is None and other["price"]["min"] is not None:
        out["price"] = other["price"]
    if out["status"] == "unknown" and other["status"] != "unknown":
        out["status"] = other["status"]
    if other["status"] == "sold_out" and base["status"] in ("unknown", "few_left"):
        out["status"] = "sold_out"
    out["genres"] = sorted(set(base["genres"]) | set(other["genres"]))
    for k in ("lat", "lng", "address"):
        if not out["venue"].get(k) and other["venue"].get(k):
            out["venue"] = dict(out["venue"], **{k: other["venue"][k]})
    if not out.get("image"):
        out["image"] = other.get("image")
    for k in ("end", "start"):
        if (not out.get(k) or len(out[k]) < 16) and other.get(k) and len(other[k]) >= 16:
            out[k] = other[k]
    out["extra"] = dict(base.get("extra") or {})
    for flag in ("door", "midnight"):
        out["extra"][flag] = bool(out["extra"].get(flag) or (other.get("extra") or {}).get(flag))
    if other["status"] == "sold_out_door" and out["status"] in ("sold_out", "unknown"):
        out["status"] = "sold_out_door"
    return out


def _origins(e):
    """Which pipeline+site each record came from. A manual entry pointing at Eventbrite is a different origin
    from the Eventbrite scraper, so the two can be merged at the normal threshold."""
    return {f"{l.get('origin', l['source'])}:{l['source']}" for l in e["links"]}


def _canon(url):
    u = re.sub(r"[?#].*$", "", (url or "").lower()).rstrip("/")
    m = re.search(r"eventbrite\.[a-z.]+/e/(?:.*-)?(?:tickets-)?(\d{9,})$", u)
    return f"eventbrite:{m.group(1)}" if m else re.sub(r"^https?://(www\.)?", "", u)


def dedupe(events):
    result = []
    for ev in events:
        for i, kept in enumerate(result):
            if {_canon(l["url"]) for l in ev["links"]} & {_canon(l["url"]) for l in kept["links"]}:
                result[i] = merge(kept, ev)
                break
            if not same_venue(ev, kept):
                continue
            sim = similarity(ev, kept)
            # Compare by the site each link came from (manual entries are split by via: dice, venue site, ...).
            same_src = _origins(ev) & _origins(kept)
            if (not same_src and sim >= 0.34) or (same_src and sim >= 0.75):
                result[i] = merge(kept, ev)
                break
        else:
            result.append(ev)
    return result
