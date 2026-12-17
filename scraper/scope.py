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

VENUE_TYPES = [
    ("boat", r"yacht|cruise|hornblower|city experiences|\bspirit\b|ferry|\bboat\b|vessel|sailing"),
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
    ("restaurant", r"restaurant|kitchen|grill|steakhouse|bistro|trattoria|osteria|brasserie|eatery|"
                   r"supper|dining|taqueria|ristorante"),
    ("bar", r"\bbar\b|lounge|pub\b|tavern|saloon|cocktail|taproom|brew|speakeasy|\binn\b|cantina|"
            r"wine|distillery|social|alehouse|tiki|cafe|caf[eé]|room|hideaway|club"),
]


def classify_venue(name, title=""):
    n = (name or "").lower()
    for vtype, pat in VENUE_TYPES:
        if re.search(pat, n):
            return vtype
    t = (title or "").lower()
    if re.search(VENUE_TYPES[0][1], t):
        return "boat"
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
