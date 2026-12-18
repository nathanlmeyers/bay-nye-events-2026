"""Scope filter ("nightlife-wide") + venue-type classification."""
import re

# Eventbrite format/category tags that are never nightlife.
HARD_DROP_TAGS = {
    "class, training, or workshop", "tour", "race or endurance event", "conference", "seminar or talk",
    "retreat", "camp, trip, or retreat", "expo", "convention", "attraction", "game or competition",
    "family & education", "sports & fitness", "school activities", "business & professional",
    "science & technology", "government & politics", "auto, boat & air", "home & lifestyle",
    "travel & outdoor", "religion & spirituality", "charity & causes", "film, media & entertainment",
}
NIGHTLIFE_TAGS = {
    "party or social gathering", "music", "nightlife", "concert or performance", "dance", "djs", "dj",
    "new years eve", "seasonal & holiday", "edm / electronic", "hip hop / rap", "r&b", "latin",
    "house", "techno", "disco", "jazz", "blues & jazz", "rock", "pop", "comedy", "drag", "lgbt",
    "food & drink", "spirits", "beer", "wine", "lounge", "party", "nye", "nyecelebration", "gala",
}
NYE_RE = re.compile(r"new\s*year|\bnye\b|n\.y\.e|countdown|midnight|2027|año nuevo|ano nuevo|noche vieja|"
                    r"nochevieja|hogmanay|ball\s*drop|auld lang", re.I)
DAYTIME_RE = re.compile(r"\b(brunch|yoga|hike|run\b|5k|10k|workshop|class|tour|kids|family|toddler|"
                        r"storytime|meditation|sound bath|plunge|polar bear|webinar|bootcamp)\b", re.I)

# Social/wellness events that happen on Dec 31 but aren't NYE nightlife.
EXCLUDE_TITLE_RE = re.compile(r"speed ?dating|\bsingles\b|dating event|kirtan|breathwork|meditat|\byoga\b|"
                              r"foodies \+|trivia|membership dues|career fair|hiring|webinar|networking", re.I)
# Excluded only when the event has no NYE signal of its own.
EXCLUDE_UNLESS_NYE_RE = re.compile(r"kwanzaa|christmas|book signing|exhibit", re.I)

# Venues whose names don't say what they are. Keys are lowercase names as the sources spell them; the type was
# read from the venue's own description in the listing, or is a well-known room (a speakeasy, a comedy club).
KNOWN_VENUES = {
    "bourbon & branch": "bar", "the devil's acre": "bar", "local edition": "bar", "skylark": "bar", "qbar": "bar",
    "novela": "bar", "long weekend": "bar", "rick & roxy's": "bar", "golden rule": "bar", "the brixton": "bar",
    "rockwell": "bar", "emporium san francisco": "bar", "hello stranger": "bar", "sobre mesa": "bar",
    "kaiyō rooftop": "bar", "kaiyo rooftop": "bar", "2389 mission st": "bar",
    "vanity san francisco": "club", "prive san francisco": "club", "privé san francisco": "club",
    "city nights": "club", "the grand": "club", "333 11th st": "club", "roccapulco": "club", "madarae": "club",
    "chotto matte san francisco": "restaurant", "sens": "restaurant", "m2 mimosa on grand": "restaurant",
    "palm house": "restaurant",
    "cobb's comedy club": "comedy", "punch line san francisco": "comedy", "cheaper than therapy": "comedy",
    "sessions on 15th": "comedy", "it's your move games": "comedy",
    "club fugazi": "concert_venue", "vogue theatre": "concert_venue",
    "the san francisco mint": "event_space", "the hibernia": "event_space", "811 oakland": "event_space",
    "811 oakland event venue": "event_space", "701 clay st": "event_space", "geoffreys inner circle": "event_space",
    "lake merritt veterans memorial building": "event_space", "church of 8 wheels": "event_space",
    "secret castle": "event_space", "rm 212": "event_space", "rooftop": "event_space",
}

VENUE_TYPES = [
    ("comedy", r"comedy|punch ?line|cobb'?s|laugh factory|improv\b"),
    ("boat", r"yacht|cruise|hornblower|city experiences|\bspirit\b|ferry|\bboat\b|vessel|sailing|\bship\b"),
    ("hotel", r"hotel|marriott|hilton|hyatt|fairmont|ritz|clift|palace|westin|intercontinental|st\.? regis|"
              r"four seasons|\bw san francisco|proper\b|kimpton|sonesta|omni|sheraton|mark hopkins|"
              r"top of the mark|cityscape|hotel via|1 hotel|nikko|le meridien|claremont|waterfront"),
    ("concert_venue", r"theat(er|re)|auditorium|warfield|fillmore|regency|the independent|music hall|"
                      r"august hall|bimbo|the chapel|fox oakland|fox theat|paramount|yoshi|civic|masonic|"
                      r"pier 48|shed a|chase center|bottom of the hill|cafe du nord|swedish american|"
                      r"great northern|the midway|new parish|freight|sfjazz|herbst|bill graham|"
                      r"concert|amphitheat|arena|ballroom"),
    ("club", r"public works|\baudio\b|1015 folsom|monarch|halcyon|\btemple\b|bergerac|\bf8\b|underground|"
             r"cat club|endup|space 550|715 harrison|foundry|\bbella\b|valencia room|ap[eé]ro|arcana|"
             r"there/there|continental club|fluid ?510|7th west|club 1220|oasis|beaux|the stud|dna lounge|"
             r"power exchange|audio sf|madrone|club|nightclub|discotheque|disco"),
    ("event_space", r"warehouse|\bstudios?\b|event (venue|space|center)|memorial building|veterans|gallery|"
                    r"\bloft\b|\bmint\b|castle|armory|pavilion|exploratorium|academy of sciences|museum"),
    ("restaurant", r"restaurant|kitchen|grill|steak|bistro|trattoria|osteria|brasserie|eatery|"
                   r"supper|dining|taqueria|ristorante"),
    ("bar", r"\bbar\b|lounge|pub\b|tavern|saloon|cocktail|taproom|brew|speakeasy|\binn\b|cantina|"
            r"wine|distillery|social|alehouse|tiki|cafe|caf[eé]|room|hideaway|club"),
]
# What the event is, for venues whose name gives nothing away.
TITLE_TYPES = [
    ("comedy", r"comedy|stand[- ]?up|comedian"),
    ("bar", r"\bcrawl\b"),
    ("club", r"nightclub"),
]


def classify_venue(name, title=""):
    n = (name or "").lower().replace("’", "'")
    base = n.split(",")[0].strip()
    if base in KNOWN_VENUES:
        return KNOWN_VENUES[base]
    for vtype, pat in VENUE_TYPES:
        if re.search(pat, n):
            return vtype
    t = (title or "").lower()
    for vtype, pat in [VENUE_TYPES[1]] + TITLE_TYPES:
        if re.search(pat, t):
            return vtype
    return "other"


def _start_hour(ev):
    s = ev.get("start") or ""
    m = re.search(r"T(\d\d):(\d\d)", s)
    return int(m.group(1)) + int(m.group(2)) / 60 if m else None


def _end_after_8pm(ev):
    e = ev.get("end") or ""
    if not e:
        return True
    if e[:10] > "2026-12-31":
        return True
    m = re.search(r"T(\d\d)", e)
    return bool(m and int(m.group(1)) >= 20)


def in_scope(ev):
    """Return (keep: bool, reason: str)."""
    tags = {t.lower() for t in ev.get("tags", [])}
    text = " ".join([ev.get("title", ""), (ev.get("extra") or {}).get("summary", "") or ""])
    nye = bool(NYE_RE.search(text)) or "new years eve" in tags
    hour = _start_hour(ev)
    if hour is not None and hour < 16 and not _end_after_8pm(ev):
        return False, f"daytime ({ev.get('start')}–{ev.get('end')})"
    if hour is not None and hour < 12 and not nye:
        return False, f"daytime start {ev.get('start')}"
    drop = tags & HARD_DROP_TAGS
    if drop and not (nye and tags & {"party or social gathering", "music", "concert or performance"}):
        return False, f"category {sorted(drop)}"
    if EXCLUDE_TITLE_RE.search(ev.get("title", "")):
        return False, "off-scope title (dating/wellness/etc.)"
    if EXCLUDE_UNLESS_NYE_RE.search(ev.get("title", "")) and not re.search(r"new\s*year|\bnye\b", ev.get("title", ""), re.I):
        return False, "off-scope title (holiday/other)"
    if DAYTIME_RE.search(ev.get("title", "")) and not nye:
        return False, "daytime keyword"
    vtype = ev["venue"].get("type") or classify_venue(ev["venue"]["name"], ev.get("title", ""))
    night_venue = vtype in ("bar", "club", "concert_venue")
    if "eventbrite" in ev["sources"] and not ev.get("tags") and not nye and not (night_venue and (hour or 0) >= 19):
        return False, "no tags, no NYE signal"
    if "eventbrite" in ev["sources"] and not nye and not (tags & NIGHTLIFE_TAGS):
        return False, f"not nightlife tags {sorted(tags)[:4]}"
    if "eventbrite" in ev["sources"] and not nye and hour is not None and hour < 19:
        return False, "early non-NYE event"
    return True, "ok"
