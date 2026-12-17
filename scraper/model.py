"""Common event schema + helpers shared by all sources."""
import re

STATUSES = ("available", "few_left", "sold_out", "sold_out_door", "waitlist", "free_rsvp", "door_only", "unknown")

# Text that says entry/tickets will still be sold at the door. "At the door" on its own is not enough: listings
# also say "ID checked at the door" and "show your ticket at the door".
DOOR_RE = re.compile(r"\b(tickets?|tix|entry|admission|cover|available|sold|sales?|pay|cash|purchase|buy)\W+"
                     r"(?:[\w$']+\W+){0,4}?(at|@) the door\b|"
                     r"\$\s?\d+(\.\d\d)?\W+(?:[\w$']+\W+){0,2}?(at|@) the door\b|"
                     r"\bat the door\W{1,3}\$\s?\d+|"
                     r"\bdoor (tickets?|tix|sales?|price|entry|cover)\b|\bwalk[- ]?ins?\b|"
                     r"\bdoor\s*[:=]?\s*\$\s?\d+|\$\s?\d+(\.\d\d)?\s*(at\s+)?(the\s+)?door\b|\bdoors?\s+only\b",
                     re.I)
# The same clause can say the opposite ("no tickets at the door") or make it conditional ("if any remain").
DOOR_NEG_RE = re.compile(r"\b(no|not|never|none|without|unavailable|cannot|unless|if|may|might|won[’']?t|"
                         r"can[’']?t)\b|n[’']t\b", re.I)
_SENTENCE = re.compile(r"[.!?](?=\s|$)|[;\n]+")
_CLAUSE = re.compile(r",(?=\s|$)|[|/•·()]+|\s[-–—]\s")
_CONDITION = re.compile(r"\b(if|unless)\b", re.I)


def door_evidence(*texts):
    """The clause that promises door tickets, or None. Clauses that negate or hedge it don't count, and neither
    does one that follows a condition in the same sentence ("if not sold out, tickets at the door")."""
    for t in texts:
        for sentence in _SENTENCE.split(t or ""):
            conditional = False
            for clause in _CLAUSE.split(sentence):
                if DOOR_RE.search(clause) and not DOOR_NEG_RE.search(clause) and not conditional:
                    return " ".join(clause.split())[:160]
                conditional = conditional or bool(_CONDITION.search(clause))
    return None


def door_signal(*texts):
    return door_evidence(*texts) is not None


def make_event(*, source, source_id, title, url, venue_name, address=None, city=None,
               lat=None, lng=None, start=None, end=None, price_min=None, price_max=None,
               price_text=None, is_free=False, status="unknown", venue_type=None,
               genres=None, image=None, tags=None, extra=None):
    assert status in STATUSES, status
    return {
        "id": f"{source}:{source_id}",
        "title": (title or "").strip(),
        "url": url,
        "links": [{"source": source, "url": url, "origin": source}],
        "sources": [source],
        "status_source": source,
        "venue": {
            "name": (venue_name or "").strip(),
            "address": (address or "").strip(),
            "city": city,
            "lat": float(lat) if lat not in (None, "") else None,
            "lng": float(lng) if lng not in (None, "") else None,
            "type": venue_type,
        },
        "start": start,
        "end": end,
        "price": {
            "min": price_min,
            "max": price_max,
            "text": price_text,
            "is_free": bool(is_free),
        },
        "status": status,
        "genres": genres or [],
        "image": image,
        "tags": tags or [],
        "extra": extra or {},
    }


_NUM = re.compile(r"(\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)")


def parse_price_text(text):
    """'$20-$40 + fees' -> (20.0, 40.0, is_free). Returns (None, None, False) if unparseable."""
    if not text:
        return None, None, False
    t = text.strip()
    # Remove time qualifiers like "b4 10", "before 11pm", "til 9:30" so their numbers aren't read as prices.
    t = re.sub(r"\b(b4|before|after|til|till|until|by)\s*\d{1,2}(:\d\d)?\s*(am|pm)?", " ", t, flags=re.I)
    t = re.sub(r"\b\d{1,2}(:\d\d)?\s*(am|pm)\b", " ", t, flags=re.I)
    low = t.lower()
    if low in ("$", "tba", "tbd", "?"):
        return None, None, False
    nums = [float(n.replace(",", "")) for n in _NUM.findall(t)]
    # Drop things like '21+' / '18+' age markers and years.
    age = set(float(a) for a in re.findall(r"\b(1[89]|21)\s*\+", t))
    nums = [n for n in nums if n not in age and not (2000 <= n <= 2100)]
    free = bool(re.search(r"\bfree\b|no cover", low))
    if not nums:
        return (0.0, 0.0, True) if free else (None, None, False)
    lo, hi = min(nums), max(nums)
    if free:
        lo = 0.0
    return lo, hi, lo == 0 and hi == 0


# Description text showing the event is still going at 12:00 (listed end times are sometimes placeholders).
MIDNIGHT_RE = re.compile(r"midnight|count ?down|ball ?drop|ring(ing)? in (the new year|2027)|welcome 2027|"
                         r"toast at 12|12 ?am|stroke of 12|auld lang", re.I)


def midnight_signal(*texts):
    return any(t and MIDNIGHT_RE.search(t) for t in texts)
