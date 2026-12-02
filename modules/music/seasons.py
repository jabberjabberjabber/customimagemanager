"""! @file
@brief Radio seasons: songs that belong to a time of year (Christmas, Halloween, a
"winter" playlist) play in the normal radio only in their season, and have a radio of
their own any time.

A season is {"id", "name", "terms", "start", "end"}:
  terms       comma list, matched as words against title / album / genre / tags / comment
              (and, with the semantic cutoff on, through the audio model's text side)
  start, end  "MM-DD" (a range may wrap the new year: 12-26 .. 01-02); both empty =
              never in the normal radio, only in its own

Seasons may overlap ("Winter" and "Christmas"): a song matching several plays in the
normal radio only while EVERY season it matches is on, so a Christmas song that also
mentions snow is out in January while a snow song that isn't Christmas plays all
winter. The defaults are the common holidays; more can be added.
"""
import datetime
import re

DEFAULT_SEASONS = [
    {"id": "christmas", "name": "Christmas", "start": "11-24", "end": "12-31",
     "terms": "christmas, xmas, noel, carol, jingle bells, santa, navidad, weihnacht"},
    {"id": "new_year", "name": "New Year", "start": "12-26", "end": "01-02",
     "terms": "new year, auld lang syne"},
    {"id": "hanukkah", "name": "Hanukkah", "start": "11-25", "end": "12-31",
     "terms": "hanukkah, chanukah, dreidel"},
    {"id": "valentine", "name": "Valentine's Day", "start": "02-01", "end": "02-14",
     "terms": "valentine"},
    {"id": "easter", "name": "Easter", "start": "03-20", "end": "04-25",
     "terms": "easter"},
    {"id": "halloween", "name": "Halloween", "start": "10-01", "end": "10-31",
     "terms": "halloween, spooky"},
    {"id": "thanksgiving", "name": "Thanksgiving", "start": "11-15", "end": "11-30",
     "terms": "thanksgiving"},
]

## @brief The single "seasonal terms" setting this replaces (its default: nothing to migrate).
OLD_TERMS_DEFAULT = ("christmas, xmas, noel, holiday, halloween, easter, hanukkah, "
                     "valentine, new year, thanksgiving, carol, jingle")

_MMDD = re.compile(r"^(\d{1,2})-(\d{1,2})$")


def _mmdd(v):
    """! @brief "MM-DD" (or "M-D", "MM/DD") cleaned, "" when empty; ValueError when not a date."""
    s = str(v or "").strip().replace("/", "-")
    if not s:
        return ""
    m = _MMDD.match(s)
    if not m:
        raise ValueError(f"not a MM-DD date: {v!r}")
    mo, d = int(m.group(1)), int(m.group(2))
    datetime.date(2024, mo, d)                     # a leap year: 02-29 is allowed
    return f"{mo:02d}-{d:02d}"


def _slug(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_") or "season"


def clean(v):
    """! @brief The seasons setting cleaned: a list of seasons with unique ids, names and
    terms required, dates MM-DD or both empty."""
    if not isinstance(v, list):
        raise ValueError("expected a list of seasons")
    out, ids = [], set()
    for s in v:
        if not isinstance(s, dict):
            continue
        name = str(s.get("name") or "").strip()
        terms = ", ".join(t.strip() for t in str(s.get("terms") or "").split(",") if t.strip())
        if not name or not terms:
            continue
        start, end = _mmdd(s.get("start")), _mmdd(s.get("end"))
        if bool(start) != bool(end):
            raise ValueError(f"season {name!r}: give both a start and an end, or neither")
        sid = str(s.get("id") or "").strip() or _slug(name)
        if not re.match(r"^[\w-]+$", sid) or sid in ids:
            sid = _slug(name)
        while sid in ids:
            sid += "_"
        ids.add(sid)
        out.append({"id": sid, "name": name, "terms": terms, "start": start, "end": end})
    return out


def today():
    """! @brief Today's date (one place for tests to pin it)."""
    return datetime.date.today()


def active(season, today=None):
    """! @brief True when `today` (a date; default today) is inside the season's range,
    which may wrap the new year. A season without dates is never on."""
    if not season.get("start") or not season.get("end"):
        return False
    t = today or globals()["today"]()
    a = tuple(int(x) for x in season["start"].split("-"))
    b = tuple(int(x) for x in season["end"].split("-"))
    d = (t.month, t.day)
    return a <= d <= b if a <= b else (d >= a or d <= b)


def _terms(season):
    return [t.strip().lower() for t in season.get("terms", "").split(",") if t.strip()]


def classify(rows, seasons, semantic=None):
    """! @brief {rel_path: {season id, ...}} for the songs that belong to a season.
    @param rows      dicts with rel_path, title, album, genre, tags, comment
    @param semantic  fn(term) -> set of rel_paths the audio model puts near it, or None
    """
    out = {}
    for s in seasons:
        terms = _terms(s)
        if not terms:
            continue
        rx = re.compile(r"\b(?:" + "|".join(re.escape(t) for t in terms) + r")\b")
        for r in rows:
            hay = " ".join(str(r.get(k) or "") for k in ("title", "album", "genre", "tags", "comment")).lower()
            if rx.search(hay):
                out.setdefault(r["rel_path"], set()).add(s["id"])
        if semantic is not None:
            for t in terms:
                for p in semantic(t) or ():
                    out.setdefault(p, set()).add(s["id"])
    return out


def in_normal_radio(ids, on):
    """! @brief A song of these seasons plays in the normal radio when every one is on."""
    return all(i in on for i in ids)
