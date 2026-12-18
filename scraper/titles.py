"""Tidy event titles for display. The map shows the venue name first, so a title only needs to say what the night is.

Runs after dedupe, so merging still compares the titles as the sources wrote them; the original is kept in
`title_original` and stays searchable.
"""
import re
import unicodedata

# Words kept upper case when an all-caps title is recased.
ACRONYMS = {"NYE", "DJ", "DJS", "SF", "VIP", "R&B", "EDM", "Y2K", "USA", "LGBTQ", "LGBTQ+", "BART", "MC", "II", "III",
            "IV", "NSFW", "BOGO", "BIH", "UK", "US", "LA", "NY", "NYC", "RSVP", "BYOB", "ATL", "OAK", "XO", "B2B", "RNB", "HQ", "TBA"}
SMALL = {"a", "an", "and", "as", "at", "by", "for", "in", "of", "on", "or", "the", "to", "with", "w/", "vs", "x", "&",
         "de", "del", "la", "el", "y", "con", "en"}
CITY = r"(?:san francisco|sf|oakland|the bay(?: area)?|bay area|soma|downtown oakland|the marina|marina)"
# Pipe-separated segments that only repeat the date, the place or "it's a NYE party".
FILLER = re.compile(
    r"^(?:(?:new year'?s eve|nye|new years eve)(?: party| celebration| event)?(?: 20\d\d)?(?: (?:in|at) " + CITY + r")?"
    r"|" + CITY + r"(?: nye| new year'?s eve)?(?: 20\d\d)?"
    r"|(?:nye|new year'?s eve) in " + CITY +
    r"|(?:thu(?:rsday)?,? )?(?:dec(?:ember)?\.? 31(?:st)?,?(?: 20\d\d)?|12/31(?:/20\d\d|/\d\d)?)"
    r"|20\d\d)$", re.I)
DATE = re.compile(r"\s*[-–—|,]?\s*\b(?:(?:thu(?:rsday)?,?\s+)?dec(?:ember)?\.?\s+31(?:st)?,?\s+20\d\d|12/31/(?:20)?\d\d)\b", re.I)


def _recase_word(w, first):
    core = w.strip("\"'“”‘’()[]:!?,.")
    if core.upper() in ACRONYMS or re.fullmatch(r"[\d$&/+.:\-–]+|\d+(?:st|nd|rd|th|s|am|pm|k)?", core, re.I):
        return w.upper() if core.upper() in ACRONYMS else w.lower()
    if re.search(r"[a-z]", core) and re.search(r"[A-Z]", core[1:]):
        return w  # styled on purpose: MoBLACK, HellaSecret
    low = w.lower()
    if not first and core.lower() in SMALL:
        return low
    # Capitalise each part of a hyphenated or slashed word, and after an opening quote or bracket
    # (but not after an apostrophe: "Year's", not "Year'S").
    return re.sub(r"(^[\"'“‘(\[@]*|[-/(\[])([a-zà-ÿ])", lambda m: m.group(1) + m.group(2).upper(), low)


def recase(text):
    """'NEW YEAR'S EVE 2027 - LIVE FIREWORKS' -> "New Year's Eve 2027 - Live Fireworks". Mixed-case text is kept."""
    letters = [c for c in text if c.isalpha()]
    if len(letters) < 6:
        return text
    words = text.split(" ")
    shouting = sum(c.isupper() for c in letters) / len(letters) >= 0.75

    def loud(w):
        # In a mixed-case title only words that are shouted get recased: 3+ capital letters with a vowel, so
        # acronyms and names like "DJ SM" or "FRNDS" stay as written.
        ls = re.sub(r"[^A-Za-z]", "", w)
        return len(ls) >= 3 and ls.isupper() and w.strip("\"'“”‘’()[]:!?,.").upper() not in ACRONYMS \
            and re.search(r"[AEIOUY]", ls) and not w.startswith("@")
    out, first = [], True
    for w in words:
        out.append(_recase_word(w, first) if w and (shouting or loud(w)) else w)
        if w:
            first = bool(re.search(r"[:|\-–—!?]$", w)) or w in ("-", "–", "—", "|")
    return " ".join(out)


def _plain(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def _venue_words(venue):
    v = re.sub(r"\s*\(.*?\)|,.*$", "", _plain(venue or "")).strip().lower()
    v = re.sub(r"\s+(san francisco|sf|oakland)$", "", v)
    return v


def clean_title(title, venue=""):
    t = " ".join((title or "").replace("’", "'").split())
    if not t:
        return t
    t = DATE.sub("", t)
    # Split on pipes and keep only the segments that add something.
    parts = [p.strip(" -–—") for p in re.split(r"\s+\|\s+|\s*\|\s*", t) if p.strip(" -–—")]
    vw = _venue_words(venue)
    keep = [p for i, p in enumerate(parts)
            if i == 0 or not (FILLER.match(p.strip(" !.")) or (vw and p.lower().strip(" !.") in (vw, "at " + vw, "@ " + vw)))]
    t = " | ".join(keep) if keep else parts[0]
    t = recase(t)
    # The venue is shown above the title, so "... at Venue" / "... @ Venue" at the end only repeats it.
    if vw and len(vw) >= 3:
        m = re.search(r"\s+(?:@|at|-|–|—)\s+(?:the\s+)?" + re.escape(vw) + r"(?:\s+(?:san francisco|sf|oakland|nightclub))?\W*$",
                      _plain(t), re.I)
        # Accents are ignored when matching ("Privé" / "Prive"); that keeps the length, so the index is valid in t.
        if m and m.start() >= 6 and len(_plain(t)) == len(t):
            t = t[:m.start()]
    t = re.sub(r"\s*!{2,}", "!", t)
    t = re.sub(r"\s+([!?.,:])", r"\1", t)
    t = re.sub(r"\s*\((?:\s*)\)", "", t)
    return t.strip(" -–—|,:")
