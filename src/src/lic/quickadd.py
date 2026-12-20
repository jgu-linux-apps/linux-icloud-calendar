"""Quick add: turn a plain sentence (Polish or English) into event fields.

    "Dentysta piątek 15:00"            -> Dentysta, next Friday 15:00-16:00
    "Lunch with Anna tomorrow 1pm-2:30pm @ Bistro"
    "Urodziny mamy 24 grudnia"          -> all-day event
    "Spotkanie jutro o piętnastej przez 2 godziny"  (spoken style, from voice input)

parse() never fails: anything it does not understand stays in the title.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, time, timedelta


def _fold(s: str) -> str:
    """lower-case, no Polish diacritics (ł -> l), so 'środę' == 'srode'."""
    s = s.lower().replace("ł", "l")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


# ------------------------------------------------------------------ vocab (folded)
WEEKDAYS = {}
for i, names in enumerate((
        ("poniedzialek", "poniedzialku", "pon", "monday", "mon"),
        ("wtorek", "wtorku", "wt", "tuesday", "tue", "tues"),
        ("sroda", "srode", "srody", "sr", "wednesday", "wed"),
        ("czwartek", "czwartku", "czw", "thursday", "thu", "thurs"),
        ("piatek", "piatku", "pt", "friday", "fri"),
        ("sobota", "sobote", "soboty", "sob", "saturday", "sat"),
        ("niedziela", "niedziele", "niedzieli", "nd", "ndz", "sunday", "sun"))):
    for n in names:
        WEEKDAYS[n] = i

MONTHS = {}
for i, names in enumerate((
        ("styczen", "stycznia", "sty", "january", "jan"),
        ("luty", "lutego", "lut", "february", "feb"),
        ("marzec", "marca", "mar", "march"),
        ("kwiecien", "kwietnia", "kwi", "april", "apr"),
        ("maj", "maja", "may"),
        ("czerwiec", "czerwca", "cze", "june", "jun"),
        ("lipiec", "lipca", "lip", "july", "jul"),
        ("sierpien", "sierpnia", "sie", "august", "aug"),
        ("wrzesien", "wrzesnia", "wrz", "september", "sep", "sept"),
        ("pazdziernik", "pazdziernika", "paz", "october", "oct"),
        ("listopad", "listopada", "lis", "november", "nov"),
        ("grudzien", "grudnia", "gru", "december", "dec")), start=1):
    for n in names:
        MONTHS[n] = i

RELATIVE = {"dzis": 0, "dzisiaj": 0, "today": 0, "tonight": 0, "jutro": 1, "tomorrow": 1,
            "pojutrze": 2}

# spoken Polish hours: "o piętnastej", "o dwudziestej pierwszej"
_ORD = {"pierwszej": 1, "drugiej": 2, "trzeciej": 3, "czwartej": 4, "piatej": 5, "szostej": 6,
        "siodmej": 7, "osmej": 8, "dziewiatej": 9, "dziesiatej": 10, "jedenastej": 11,
        "dwunastej": 12, "trzynastej": 13, "czternastej": 14, "pietnastej": 15, "szesnastej": 16,
        "siedemnastej": 17, "osiemnastej": 18, "dziewietnastej": 19, "dwudziestej": 20,
        "zerowej": 0, "polnocy": 0}
_MIN_WORDS = {"piec": 5, "dziesiec": 10, "pietnascie": 15, "dwadziescia": 20, "trzydziesci": 30,
              "czterdziesci": 40, "piecdziesiat": 50}
_EN_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
           "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
_PL_NUM = {"jeden": 1, "jedna": 1, "jedną": 1, "dwa": 2, "dwie": 2, "trzy": 3, "cztery": 4, "piec": 5,
           "szesc": 6, "pol": 0.5}

PM_WORDS = {"wieczorem", "popoludniu", "pm", "p.m.", "evening", "afternoon", "tonight"}
AM_WORDS = {"rano", "am", "a.m.", "morning", "przedpoludniem"}
# little words that only glue a date/time to the sentence: dropped when next to one
GLUE = {"o", "w", "we", "na", "od", "do", "at", "on", "in", "from", "to", "until", "till", "by",
        "godz", "godz.", "godzinie", "godzina", "przez", "for", "the", "next", "this", "ten", "ta",
        "ta", "przyszly", "przyszla", "przyszlym", "przyszla", "nastepny", "nastepna", "this",
        "-", "–", "za", "after"}

_TIME_RE = re.compile(r"^(\d{1,2})(?:[:.](\d{2}))?(am|pm|a\.m\.|p\.m\.|h)?$")
_RANGE_RE = re.compile(r"^(\d{1,2}(?:[:.]\d{2})?(?:am|pm)?)[-–](\d{1,2}(?:[:.]\d{2})?(?:am|pm)?)$")
_DATE_RE = re.compile(r"^(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?\.?$")
_ISO_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")


def _hm(tok):
    """'15', '15:30', '3pm', '9.15' -> (h, m, ampm|None) or None."""
    m = _TIME_RE.match(tok)
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    suf = (m.group(3) or "").replace(".", "")
    if h > 24 or mi > 59:
        return None
    return h, mi, (suf if suf in ("am", "pm") else None)


def _apply_ampm(h, ap):
    if ap == "pm" and h < 12:
        return h + 12
    if ap == "am" and h == 12:
        return 0
    return h


def parse(text: str, today: date | None = None, now: datetime | None = None) -> dict:
    """Returns {"summary", "location", "start", "end", "allday"} (start/end naive datetimes,
    or dates for all-day events), plus "understood": True when a date or time was found."""
    today = today or date.today()
    now = now or datetime.now()
    raw = text.strip()
    location = ""
    if "@" in raw:                              # "Lunch @ Bistro Warszawa"
        raw, location = (p.strip() for p in raw.split("@", 1))
    # speech-to-text punctuation: "Dentysta, piątek, 15:00." / "3 p.m."
    raw = re.sub(r"\b([ap])\.\s?m\.?", r"\1m", raw, flags=re.I)
    raw = re.sub(r"(?<!godz)[.,!?;]+(?=\s|$)", "", raw)
    toks = re.findall(r"\S+", raw)
    f = [_fold(t).strip(",;!?") for t in toks]
    used = [False] * len(toks)
    day = None
    t1 = t2 = None              # (h, m)
    dur = None                  # timedelta
    ampm = None
    n = len(toks)

    def take(*idx):
        for k in idx:
            used[k] = True

    i = 0
    while i < n:
        w = f[i]
        nxt = f[i + 1] if i + 1 < n else ""
        # --- relative days
        if w in RELATIVE and day is None:
            day = today + timedelta(days=RELATIVE[w])
            if w == "tonight":
                ampm = "pm"
            take(i)
        elif w == "day" and i > 1 and f[i - 2:i] == ["the", "after"] and nxt == "tomorrow":
            pass
        # "za 3 dni" / "in 3 days" / "za tydzień" / "in a week"
        elif w in ("za", "in") and i + 1 < n and day is None and (
                nxt in ("tydzien", "week") or (i + 2 < n and f[i + 2] in ("tydzien", "week", "tygodnie", "weeks"))
                or (i + 2 < n and f[i + 2] in ("dni", "dzien", "days", "day"))):
            if nxt in ("tydzien", "week"):
                day = today + timedelta(days=7)
                take(i, i + 1)
            else:
                num = int(nxt) if nxt.isdigit() else _EN_NUM.get(nxt, _PL_NUM.get(nxt, 0)) if nxt != "a" else 1
                mult = 7 if f[i + 2] in ("tydzien", "week", "tygodnie", "weeks") else 1
                if num:
                    day = today + timedelta(days=int(num) * mult)
                    take(i, i + 1, i + 2)
        # --- weekdays
        elif w in WEEKDAYS and day is None and not (w in ("sie", "pt", "sr", "wt", "nd", "sun", "sat", "mar", "may")
                                                      and not _looks_dateish(f, i)):
            wd = WEEKDAYS[w]
            delta = (wd - today.weekday()) % 7
            prev = f[i - 1] if i else ""
            prev2 = f[i - 2] if i > 1 else ""
            if delta == 0 or prev in ("next", "przyszly", "przyszla", "przyszlym", "nastepny", "nastepna") \
                    or prev2 == "next":
                delta = delta or 7
            day = today + timedelta(days=delta)
            take(i)
        # --- 24.12 / 24.12.2026 / 24/12  (but "15.30" with a time-ish context is a time)
        elif _DATE_RE.match(w) and day is None and not _time_context(f, i):
            m = _DATE_RE.match(w)
            d_, mo = int(m.group(1)), int(m.group(2))
            y = m.group(3)
            day = _mk_date(d_, mo, int(y) + (2000 if y and len(y) == 2 else 0) if y else None, today)
            if day:
                take(i)
        elif _ISO_RE.match(w) and day is None:
            m = _ISO_RE.match(w)
            try:
                day = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                take(i)
            except ValueError:
                pass
        # --- "24 grudnia" / "24 dec"
        elif w.isdigit() and nxt in MONTHS and day is None and 1 <= int(w) <= 31:
            y = int(f[i + 2]) if i + 2 < n and re.fullmatch(r"20\d\d", f[i + 2]) else None
            day = _mk_date(int(w), MONTHS[nxt], y, today)
            if day:
                take(i, i + 1)
                if y:
                    take(i + 2)
        # --- "december 24" / "dec 24th"
        elif w in MONTHS and re.fullmatch(r"\d{1,2}(st|nd|rd|th)?", nxt) and day is None \
                and (len(w) > 3 or w in ("may",) or True):
            y = int(f[i + 2]) if i + 2 < n and re.fullmatch(r"20\d\d", f[i + 2]) else None
            day = _mk_date(int(re.match(r"\d+", nxt).group()), MONTHS[w], y, today)
            if day:
                take(i, i + 1)
                if y:
                    take(i + 2)
        # --- time ranges "15-16", "15:00-16:30"
        elif _RANGE_RE.match(w) and t1 is None:
            a, b = (_hm(x) for x in _RANGE_RE.match(w).groups())
            if a and b:
                ap = b[2] or a[2]
                t1 = (_apply_ampm(a[0], a[2] or ap), a[1])
                t2 = (_apply_ampm(b[0], b[2] or ap), b[1])
                take(i)
        # --- "od 15 do 17" / "from 3 to 5pm"
        elif w in ("od", "from") and _hm(nxt) and i + 3 < n and f[i + 2] in ("do", "to", "until", "-", "–") \
                and _hm(f[i + 3]) and t1 is None:
            a, b = _hm(nxt), _hm(f[i + 3])
            ap = b[2] or a[2]
            t1 = (_apply_ampm(a[0], a[2] or ap), a[1])
            t2 = (_apply_ampm(b[0], b[2] or ap), b[1])
            take(i, i + 1, i + 2, i + 3)
        # --- "przez 2 godziny" / "for 2 hours" / "na 30 min" / "for 90 minutes"
        elif w in ("przez", "for", "na") and dur is None and i + 2 < n and _num(nxt) is not None \
                and _unit(f[i + 2]):
            dur = timedelta(minutes=_num(nxt) * _unit(f[i + 2]))
            take(i, i + 1, i + 2)
        elif w in ("przez", "for", "na") and dur is None and nxt and _unit(nxt) and nxt in (
                "godzine", "hour", "godz", "h"):
            dur = timedelta(hours=1)
            take(i, i + 1)
        elif w in ("pol", "half") and nxt in ("godziny", "hour", "an") and dur is None:
            dur = timedelta(minutes=30)
            take(i, i + 1)
            if nxt == "an" and i + 2 < n and f[i + 2] == "hour":
                take(i + 2)
        # --- spoken Polish hour "o piętnastej [trzydzieści]"
        elif w in _ORD and t1 is None:
            h = _ORD[w]
            j = i + 1
            if w == "dwudziestej" and nxt in _ORD and 1 <= _ORD[nxt] <= 4:
                h = 20 + _ORD[nxt]
                j += 1
            mi = 0
            if j < n and f[j] in _MIN_WORDS:
                mi = _MIN_WORDS[f[j]]
                if j + 1 < n and f[j + 1] in _MIN_WORDS and _MIN_WORDS[f[j + 1]] < 10:
                    mi += _MIN_WORDS[f[j + 1]]
                    j += 1
                j += 1
            elif j < n and re.fullmatch(r"\d{2}", f[j]):
                mi = int(f[j])
                j += 1
            t1 = (h % 24, mi)
            take(*range(i, j))
            i = j
            continue
        elif w in ("poludnie", "noon", "poludniu") and t1 is None and not (w == "poludniu" and i and f[i - 1] == "po"):
            t1 = (12, 0)
            take(i)
        elif w == "midnight" and t1 is None:
            t1 = (0, 0)
            take(i)
        # --- plain times "15:00", "3pm", "o 15", "at 9", "godz. 9"
        elif _hm(w) and t1 is None and (":" in w or _hm(w)[2] or w.endswith("h") or
                                        (i and f[i - 1] in ("o", "at", "godz", "godz.", "godzinie", "około", "okolo"))
                                        or (nxt in ("am", "pm", "a.m.", "p.m.", "rano", "wieczorem"))
                                        or ("." in w and _time_context(f, i))):
            h, mi, ap = _hm(w)
            if nxt in ("am", "pm", "a.m.", "p.m."):
                ap = nxt.replace(".", "")
                take(i + 1)
            t1 = (_apply_ampm(h, ap), mi)
            take(i)
            # "15:00 do 17:00" / "3 to 5"
            if i + 2 < n and f[i + 1] in ("do", "to", "until", "-", "–") and _hm(f[i + 2]) and t2 is None:
                b = _hm(f[i + 2])
                ap2 = b[2] or ap
                t2 = (_apply_ampm(b[0], ap2), b[1])
                take(i + 1, i + 2)
        elif w in _EN_NUM and nxt in ("pm", "am", "p.m.", "a.m.", "oclock", "o'clock") and t1 is None:
            ap = nxt.replace(".", "") if nxt[0] in "ap" else None
            t1 = (_apply_ampm(_EN_NUM[w], ap), 0)
            take(i, i + 1)
        elif w in PM_WORDS or (w == "po" and nxt == "poludniu"):
            if w == "po":
                take(i, i + 1)
            else:
                take(i)
            ampm = "pm"
        elif w in AM_WORDS:
            ampm = "am" if w not in ("rano",) else "am"
            take(i)
        i += 1

    # rano/wieczorem/pm after a bare hour
    if t1 and ampm:
        t1 = (_apply_ampm(t1[0], ampm), t1[1])
        if t2:
            t2 = (_apply_ampm(t2[0], ampm), t2[1])
    elif t1 and t1[0] < 7 and not any(f[k] in ("am", "a.m.") for k in range(n)):
        # "o 3" almost always means 15:00 in a calendar
        t1 = (t1[0] + 12, t1[1])
        if t2 and t2[0] < 12:
            t2 = (t2[0] + 12, t2[1])

    # drop glue words next to consumed tokens
    changed = True
    while changed:
        changed = False
        for k in range(n):
            if not used[k] and f[k] in GLUE:
                if (k + 1 < n and used[k + 1]) or (k and used[k - 1] and f[k] in ("-", "–", "the")):
                    used[k] = changed = True
    words = [toks[k] for k in range(n) if not used[k]]
    summary = " ".join(words).strip(" ,;-–")
    summary = summary[:1].upper() + summary[1:]

    understood = day is not None or t1 is not None
    if t1 is None:
        d = day or today
        return dict(summary=summary, location=location, start=d, end=d + timedelta(days=1),
                    allday=True, understood=understood)
    d = day
    if d is None:
        d = today
        if datetime.combine(d, time(t1[0] % 24, t1[1])) < now:
            d = today + timedelta(days=1)       # "Call Anna 9:00" said at 14:00 -> tomorrow
    start = datetime.combine(d, time(t1[0] % 24, t1[1]))
    if t2:
        end = datetime.combine(d, time(t2[0] % 24, t2[1]))
        if end <= start:
            end += timedelta(days=1)
    else:
        end = start + (dur or timedelta(hours=1))
    return dict(summary=summary, location=location, start=start, end=end, allday=False,
                understood=understood)


def _num(w):
    if w.isdigit():
        return int(w)
    if w in ("pol", "half"):
        return 0.5
    if w in ("a", "an"):
        return 1
    v = _EN_NUM.get(w) or _PL_NUM.get(w)
    if v is None and re.fullmatch(r"\d+[.,]5", w):
        return float(w.replace(",", "."))
    return v


def _unit(w):
    """minutes per unit, or None."""
    if w in ("godzina", "godzine", "godziny", "godzin", "godz", "h", "hour", "hours", "hrs", "hr"):
        return 60
    if w in ("minut", "minuty", "minute", "min", "minutes", "mins", "m"):
        return 1
    return None


def _time_context(f, i):
    prev = f[i - 1] if i else ""
    return prev in ("o", "at", "godz", "godz.", "godzinie", "od", "from")


def _looks_dateish(f, i):
    """Short ambiguous words (e.g. 'sie' is also Polish 'się') count as weekdays only when
    written with a dot or preceded by a preposition."""
    prev = f[i - 1] if i else ""
    return prev in ("w", "we", "on", "next", "this", "do", "przyszly", "przyszla")


def _mk_date(d, mo, y, today):
    try:
        if y:
            return date(y, mo, d)
        c = date(today.year, mo, d)
        return c if c >= today else date(today.year + 1, mo, d)
    except ValueError:
        return None
