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


def _status_source(e):
    return e.get("status_source") or e["id"].split(":")[0]


def _status_checked(e):
    """When the status of e was read: carried from an earlier merge or build, else its source's read time."""
    return e.get("status_checked") or (e.get("checked") or {}).get(_status_source(e))


def merge(a, b):
    """Merge b into a, keeping the richer record as the base."""
    base, other = (a, b) if _primary_rank(a) >= _primary_rank(b) else (b, a)
    out = dict(base)
    out["links"] = base["links"] + [l for l in other["links"] if l["url"] not in {x["url"] for x in base["links"]}]
    out["sources"] = sorted(set(base["sources"]) | set(other["sources"]))
    out["merged_ids"] = base.get("merged_ids", [base["id"]]) + other.get("merged_ids", [other["id"]])
    if out["price"]["min"] is None and other["price"]["min"] is not None:
        out["price"] = other["price"]
    took = False  # did the ticket status come from the other record?
    if out["status"] == "unknown" and other["status"] != "unknown":
        out["status"], took = other["status"], True
    if other["status"] == "sold_out" and base["status"] in ("unknown", "few_left"):
        out["status"], took = "sold_out", True
    out["genres"] = sorted(set(base["genres"]) | set(other["genres"]))
    if out["venue"].get("lat") is None and other["venue"].get("lat") is not None:
        # The pin comes from the other record, so its accuracy label does too.
        out["venue"] = dict(out["venue"], **{k: other["venue"].get(k) for k in ("lat", "lng", "geo")})
    if not out["venue"].get("address") and other["venue"].get("address"):
        out["venue"] = dict(out["venue"], address=other["venue"]["address"])
    if not out.get("image"):
        out["image"] = other.get("image")
    for k in ("end", "start"):
        if (not out.get(k) or len(out[k]) < 16) and other.get(k) and len(other[k]) >= 16:
            out[k] = other[k]
    out["extra"] = dict(base.get("extra") or {})
    for k, v in (other.get("extra") or {}).items():
        if out["extra"].get(k) in (None, "") and v not in (None, ""):
            out["extra"][k] = v  # keep the other record's notes, age limit, door quote...
    for flag in ("door", "midnight"):
        out["extra"][flag] = bool(out["extra"].get(flag) or (other.get("extra") or {}).get(flag))
    if other["status"] == "sold_out_door" and out["status"] == "unknown":
        out["status"], took = "sold_out_door", True
    elif other["status"] == "sold_out_door" and out["status"] == "sold_out":
        out["status"] = "sold_out_door"  # the seller still supplies "sold out"; the other record adds the door promise
    winner, loser = (other, base) if took else (base, other)
    out["status_source"] = _status_source(winner)
    # The status keeps the date its own record was read. `checked` below is the newest read per source, and two
    # hand-entered pages share the source "manual": re-reading one of them says nothing about the other's status.
    out["status_checked"] = _status_checked(winner)
    if loser["status"] == out["status"] != "unknown" and _status_source(loser) == out["status_source"]:
        # Both records report this status from the same kind of source, so the later read confirms it.
        out["status_checked"] = max(filter(None, (out["status_checked"], _status_checked(loser))), default=None)
    out["checked"] = dict(other.get("checked") or {})
    for src, when in (base.get("checked") or {}).items():
        out["checked"][src] = max(filter(None, (when, out["checked"].get(src))), default=None)
    return out


def _origins(e):
    """Which pipeline+site each record came from. A manual entry pointing at Eventbrite is a different origin
    from the Eventbrite scraper, so the two can be merged at the normal threshold."""
    return {f"{l.get('origin', l['source'])}:{l['source']}" for l in e["links"]}


_TRACKING = re.compile(r"(utm_\w+|aff\w*|ref\w*|fbclid|gclid|igshid|mc_[ce]id|img_index|source|src|_ga|restref)=")


def _canon(url):
    """A link reduced to the ticket site's own event id where we can read one, so two spellings of one page match."""
    u, _, query = re.sub(r"#.*$", "", (url or "").lower()).partition("?")
    u = u.rstrip("/")
    # Some sites put the event in the query (OpenTable: ?rid=..&experienceId=..), so only tracking tags are dropped.
    keep = sorted(p for p in query.split("&") if p and not _TRACKING.match(p))
    for site, pat in (("eventbrite", r"eventbrite\.[a-z.]+/e/(?:.*-)?(?:tickets-)?(\d{9,})$"),
                      ("ticketweb", r"ticketweb\.com/event/(?:.*/)?(\d{6,})$"),
                      ("ra", r"ra\.co/events/(\d+)$")):
        m = re.search(pat, u)
        if m:
            return f"{site}:{m.group(1)}"
    return re.sub(r"^https?://(www\.)?", "", u) + ("?" + "&".join(keep) if keep else "")


def _links(e):
    return {_canon(l["url"]) for l in e["links"]}


def _sites(links):
    """Ticket sites whose event id we can read from the link (see _canon). Other sites spell one page several
    ways, so two different links there say nothing."""
    return {l.split(":")[0] for l in links if re.match(r"(eventbrite|ticketweb|ra):\d", l)}


def _other_listing(la, lb):
    """Both records have an id on the same ticket site and the ids differ, so that site lists them separately
    (two cruises from one pier, a comedy show and the dance party after it)."""
    return not (la & lb) and bool(_sites(la) & _sites(lb))


def _minutes(iso):
    """Minutes since Dec 31 00:00, or None when only the date is known."""
    if not iso or len(iso) < 16:
        return None
    return (1440 if iso[:10] > "2026-12-31" else 0) + int(iso[11:13]) * 60 + int(iso[14:16])


def _different_slot(a, b):
    """An early show and a late one at the same venue are separate events, however alike the titles are."""
    sa, sb = _minutes(a.get("start")), _minutes(b.get("start"))
    if sa is None or sb is None:
        return False
    ea, eb = _minutes(a.get("end")), _minutes(b.get("end"))
    if (ea is not None and ea <= sb) or (eb is not None and eb <= sa):
        return True  # one is over before the other starts
    return abs(sa - sb) >= 180


def _same_hours(a, b):
    """No published start or end time disagrees."""
    return all(x is None or y is None or x == y
               for x, y in ((_minutes(a.get(k)), _minutes(b.get(k))) for k in ("start", "end")))


def _members(e):
    """The original records folded into e. A merged record shows only its primary's title and venue, so later
    records are compared with every member; otherwise the result depends on the order records arrive in."""
    return e.get("_members") or [e]


def _jaccard(a, b):
    ta, tb = tokens(a["title"]), tokens(b["title"])
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def _same_party(ev, kept, links=None):
    """How strongly ev looks like the party in kept: (title similarity, hours agree), or (0, False) for no match.

    Needs the same venue, overlapping hours and a similar enough title. `links` adds the links of records ev is
    already being merged with. When both sides have different ids on one ticket site, that site treats them as
    separate listings, so they only merge if the two listings themselves read as duplicates (nearly the same
    words, not just a shared "fireworks cruise", and the same hours).
    """
    links = links or _links(ev)
    here = [m for m in _members(kept) if same_venue(ev, m) and not _different_slot(ev, m)]
    if _other_listing(links, _links(kept)):
        shared = _sites(links) & _sites(_links(kept))
        return max(((j, True) for j in (_jaccard(ev, m) for m in here
                                        if _sites(_links(m)) & shared and _same_hours(ev, m)) if j >= 0.7),
                   default=(0, False))
    # Compare by the site each link came from (manual entries are split by via: dice, venue site, ...).
    return max(((sim, _same_hours(ev, m)) for m in here for sim in [similarity(ev, m)]
                if sim >= (0.75 if _origins(ev) & _origins(m) else 0.34)), default=(0, False))


def dedupe(events):
    """Merge each event into every earlier record it shares a ticket link with, plus the earlier record that
    looks most like the same party.

    An event can connect two records that didn't match each other (a 19hz row carrying the AXS link of one record
    and the title of another), so all of them are folded into one. Stopping at the first match used to leave the
    other record on the map as a duplicate pin with a different price.
    """
    result = []
    for ev in events:
        links = _links(ev)
        hits = [i for i, kept in enumerate(result) if links & _links(kept)]
        group = links.union(*(_links(result[i]) for i in hits))
        # The best title match (then matching hours), not the first: a venue often has several listings that night.
        (score, _), fuzzy = max(((_same_party(ev, kept, group), -i) for i, kept in enumerate(result)
                                 if i not in hits), default=((0, False), 0))
        if score:
            hits = sorted(hits + [-fuzzy])
        if not hits:
            result.append(ev)
            continue
        members = [m for i in hits for m in _members(result[i])] + [ev]
        merged = result[hits[0]]
        for i in hits[1:]:
            merged = merge(merged, result[i])
        result[hits[0]] = dict(merge(merged, ev), _members=members)
        for i in reversed(hits[1:]):
            del result[i]
    for e in result:
        e.pop("_members", None)
    return result
