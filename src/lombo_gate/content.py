"""Content rules: which requests are declined or held because of what they are, not how big. Pure, like core.py.

judge() takes the small dict extract() builds from Seerr's title details (/api/v1/movie/{id}, /api/v1/tv/{id}):

decline  TMDB marks the title adult, or a TV show matches a block list (BLOCK_TV_NAMES, BLOCK_TV_EXACT,
         BLOCK_TV_GENRES; all empty unless you set them)
hold     an NC-17 / X / XXX rating, an explicit TMDB keyword, or junk metadata: it needs a STRONG signal or TWO weak
         ones, so mainstream titles pass

The keyword lists and thresholds below are the rules; change them here (see the adapt skill).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

DENY_CERTS = {"nc-17", "x", "xxx"}  # movies: hold
DENY_CERTS_TV = {"x", "xxx"}  # TV: hold ("NR" counts only with an ADULT_HINTS keyword)
# TMDB keyword name -> id (None: no exact TMDB keyword; the name still matches if TMDB ever uses it).
EXPLICIT: dict[str, int | None] = {
    "pornography": 445,
    "porn": 389641,
    "erotica": 325693,
    "softcore": 155477,
    "hardcore": 375524,
    "hardcore sex": 379687,
    "sex film": None,
    "adult film": None,
    "erotic movie": 190370,
    "erotic film": 343572,
    "sexploitation": 10053,
    "hentai": 198385,
    "porn star": 7344,
    "pornographic": None,
}
WEAK: dict[str, int | None] = {"erotic": 256466}  # never holds on its own
TOPICAL = {"pornography"}  # also tags films ABOUT the subject: on a well-known title it is only a weak signal
ADULT_HINTS = {"nudity", "sex", "sexuality", "adult", "erotic", "explicit sex"}
MAINSTREAM_VOTES = 2000  # a topical keyword on a title with this many votes is weak
MIN_POPULARITY = 0.5  # below this AND under OBSCURE_VOTES votes: an almost unknown title (weak)
OBSCURE_VOTES = 5


@dataclass(frozen=True)
class Verdict:
    action: str  # "decline" or "hold"
    reason: str


@dataclass(frozen=True)
class Blocks:
    """TV shows to decline: a name that contains one of `names` or equals one of `exact`, or a genre in `genres`."""

    names: frozenset[str] = frozenset()
    exact: frozenset[str] = frozenset()
    genres: frozenset[str] = frozenset()


def lower_set(items: Iterable[Any]) -> frozenset[str]:
    return frozenset(s for s in (str(x).strip().lower() for x in items) if s)


def _keywords(d: Mapping[str, Any]) -> list[tuple[Any, str]]:
    """[(id, lower-case name)] from Seerr's list or TMDB's raw {keywords|results: [...]}."""
    kw = d.get("keywords")
    if isinstance(kw, dict):
        kw = kw.get("keywords") or kw.get("results") or []
    return [(k.get("id"), str(k.get("name") or "").strip().lower()) for k in kw or [] if isinstance(k, dict)]


def _certs(d: Mapping[str, Any], country: str) -> list[str]:
    """Ratings for one country: a movie's from `releases`, a show's from `contentRatings`. A movie counts once, by its
    ORIGINAL release (earliest theatrical rating, else earliest rating), so a later unrated re-release marked NC-17
    does not hold a film that was rated R."""
    found: list[Any] = []
    if isinstance(d.get("certification"), str):
        found.append(d["certification"])
    rows = []  # (not theatrical, date, rating)
    for key in ("releases", "release_dates"):
        block = d.get(key)
        for entry in (block.get("results") if isinstance(block, dict) else block) or []:
            if isinstance(entry, dict) and str(entry.get("iso_3166_1", "")).upper() == country:
                for rd in entry.get("release_dates") or []:
                    rd = rd if isinstance(rd, dict) else {}
                    cert = str(rd.get("certification") or "").strip()
                    if cert:
                        rows.append((rd.get("type") not in (2, 3), str(rd.get("release_date") or ""), cert))
    if rows:
        found.append(min(rows)[2])
    block = d.get("contentRatings")
    for entry in (block.get("results") if isinstance(block, dict) else block) or []:
        if isinstance(entry, dict) and str(entry.get("iso_3166_1", "")).upper() == country:
            found.append(entry.get("rating") or "")
    return [c.strip().upper() for c in found if isinstance(c, str) and c.strip()]


def extract(d: Any, kind: str, country: str) -> dict[str, Any]:
    """Seerr title details -> what judge() reads. Tolerant of missing or odd fields."""
    d = d if isinstance(d, dict) else {}
    movie = kind == "movie"
    runtime = d.get("runtime") if movie else next((r for r in d.get("episodeRunTime") or [] if r), None)
    number = (int, float)
    return {
        "kind": "movie" if movie else "tv",
        "adult": d.get("adult") is True,
        "name": str(d.get("name") or d.get("title") or ""),
        "certs": _certs(d, country.upper()),
        "keywords": _keywords(d),
        "runtime": runtime or None,
        "date": (d.get("releaseDate") if movie else d.get("firstAirDate")) or None,
        "poster": d.get("posterPath") or None,
        "popularity": d.get("popularity") if isinstance(d.get("popularity"), number) else None,
        "votes": d.get("voteCount") if isinstance(d.get("voteCount"), number) else None,
        "genres": [str(g.get("name") or "") for g in d.get("genres") or [] if isinstance(g, dict)],
    }


def blocked_show(name: Any, blocks: Blocks) -> bool:
    name = str(name or "").lower().replace("\u2019", "'").strip()  # TMDB writes some apostrophes typographically
    return bool(name) and (name in blocks.exact or any(b in name for b in blocks.names))


def judge(meta: Mapping[str, Any], blocks: Blocks, today: str) -> Verdict | None:
    """None = fine. Decline wins over hold. A hold needs a STRONG signal (an official NC-17/X/XXX rating, an explicit
    keyword, no details at all) or TWO weak ones (a weak keyword, a topical keyword on a well-known title, unrated TV
    with an adult tag, junk metadata, an almost unknown title). Junk and obscurity checks skip upcoming titles
    (release date after `today`, an ISO date): announced films have no poster or votes yet."""
    if meta.get("adult"):
        return Verdict("decline", "marked adult by TMDB")
    kind = meta.get("kind")
    if kind == "tv" and blocked_show(meta.get("name"), blocks):
        return Verdict("decline", "on the TV block list")
    if kind == "tv" and lower_set(meta.get("genres") or []) & blocks.genres:
        return Verdict("decline", "a blocked TV genre")
    kws = meta.get("keywords") or []

    def named(table: Mapping[str, int | None]) -> list[str]:
        ids = {i for i in table.values() if i is not None}
        return sorted({name or str(i) for i, name in kws if name in table or (i is not None and i in ids)})

    explicit = named(EXPLICIT)
    weak_kw = [w for w in named(WEAK) if w not in explicit]
    certs = meta.get("certs") or []
    bad = [c for c in certs if c.lower() in (DENY_CERTS_TV if kind == "tv" else DENY_CERTS)]
    counted = set(explicit) | set(weak_kw)  # one keyword is one signal, even if it is also a hint
    soft = sorted({name for _, name in kws if name in ADULT_HINTS and name not in counted})
    pop, votes = meta.get("popularity"), meta.get("votes") or 0
    empty = not meta.get("poster") and not meta.get("runtime") and not meta.get("date") and pop is None
    upcoming = bool(meta.get("date")) and str(meta["date"]) > today
    strong: list[str] = []
    weak: list[str] = []
    if bad:
        strong.append(f"rated {bad[0]}")
    if empty:
        strong.append("no details on TMDB")
    if explicit and (any(n not in TOPICAL for n in explicit) or votes < MAINSTREAM_VOTES):
        strong.append("tagged " + ", ".join(explicit))
    elif explicit:  # only topical tags on a well-known title
        weak.append("tagged " + ", ".join(explicit))
    if weak_kw:
        weak.append("tagged " + ", ".join(weak_kw))
    if kind == "tv" and "nr" in {c.lower() for c in certs} and soft:  # unrated TV counts only with an adult tag
        weak.append("not rated, tagged " + ", ".join(soft))
    if not upcoming and not empty and not meta.get("poster") and (not meta.get("runtime") or not meta.get("date")):
        weak.append("no poster and missing runtime or release date")
    if not upcoming and pop is not None and pop < MIN_POPULARITY and votes < OBSCURE_VOTES:
        weak.append(f"almost unknown title (popularity {pop:.2f}, {votes} votes)")
    if strong or len(weak) >= 2:
        return Verdict("hold", "; ".join(strong + weak))
    return None
