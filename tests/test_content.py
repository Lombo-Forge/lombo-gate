"""Content rules (content.py), how they combine with the size rules (core.py), and the low-space pause, end to end."""

import json
from datetime import date
from pathlib import Path

import pytest

from conftest import GOOD, tv
from lombo_gate import cli, content, core
from lombo_gate.cli import main

LIVE = {"LOMBO_GATE_DRY_RUN": "false"}
TODAY = "2026-06-01"
NONE = content.Blocks()
HOUSE = content.Blocks(
    content.lower_set(["wwe", "aew", "wrestling", "smackdown", "jeopardy", "wheel of fortune", "let's make a deal"]),
    content.lower_set(["the chase", "countdown"]),
    content.lower_set(["news", "soap", "talk"]),
)


def movie(**kw):
    return {**GOOD, "keywords": [{"id": 1, "name": "heist"}], **kw}


def rel(cert):
    return {
        "results": [
            {"iso_3166_1": "CA", "release_dates": [{"certification": "R"}]},
            {"iso_3166_1": "US", "release_dates": [{"certification": ""}, {"certification": cert}]},
        ]
    }


def j(d, kind="movie", blocks=NONE, country="US"):
    return content.judge(content.extract(d, kind, country), blocks, TODAY)


def test_clean_titles_pass():
    assert j(movie()) is None
    us_ma = {"results": [{"iso_3166_1": "US", "rating": "TV-MA"}]}
    show = {"posterPath": "/p.jpg", "episodeRunTime": [40], "firstAirDate": "2010-01-01", "contentRatings": us_ma}
    assert j(show, "tv") is None


def test_adult_flag_declines():
    v = j(movie(adult=True))
    assert v is not None
    assert (v.action, v.reason) == ("decline", "marked adult by TMDB")


@pytest.mark.parametrize(
    ("cert", "held"), [("NC-17", True), ("X", True), ("xxx", True), ("R", False), ("PG-13", False)]
)
def test_movie_rating(cert, held):
    v = j(movie(releases=rel(cert)))
    assert (v is not None and v.action == "hold") == held


def test_only_the_chosen_country_counts():
    de = {"results": [{"iso_3166_1": "DE", "release_dates": [{"certification": "NC-17"}]}]}
    assert j(movie(releases=de)) is None
    assert j(movie(releases=de), country="de") is not None


def test_original_release_decides_the_rating():
    dates = [
        {"type": 3, "certification": "R", "release_date": "2004-10-29T00:00:00Z"},
        {"type": 3, "certification": "NC-17", "release_date": "2024-10-20T00:00:00Z"},
    ]
    assert j(movie(releases={"results": [{"iso_3166_1": "US", "release_dates": dates}]})) is None
    late = [{"type": 4, "certification": "NC-17", "release_date": "2015-05-29T00:00:00Z"}]
    v = j(movie(releases={"results": [{"iso_3166_1": "US", "release_dates": late}]}))
    assert v is not None
    assert v.action == "hold"


def test_unrated_tv_needs_an_adult_hint_and_a_second_signal():
    base = {"posterPath": "/p.jpg", "episodeRunTime": [40], "firstAirDate": "2010-01-01"}
    nr = {"contentRatings": {"results": [{"iso_3166_1": "US", "rating": "NR"}]}}
    assert j({**base, **nr}, "tv") is None
    v = j({**base, **nr, "keywords": [{"id": 5, "name": "Nudity"}, {"id": 6, "name": "erotic"}]}, "tv")
    assert v is not None
    assert v.action == "hold"
    assert "not rated" in v.reason
    assert j({**base, **nr, "keywords": [{"id": 5, "name": "Nudity"}]}, "tv") is None
    assert j({**base, **nr, "keywords": [{"id": 6, "name": "erotic"}]}, "tv") is None


def test_keywords_match_by_name_or_id_in_both_shapes():
    assert j(movie(keywords=[{"id": 9, "name": "Softcore"}])) is not None
    assert j(movie(keywords={"keywords": [{"id": 9, "name": "pornography"}]})) is not None
    assert j(movie(keywords={"results": [{"id": 445, "name": "renamed"}]})) is not None  # TMDB id 445
    assert j(movie(keywords=[{"id": 1, "name": "erotic thriller"}])) is None  # exact names only


def test_weak_and_topical_keywords_need_a_second_signal():
    erotic = [{"id": 1, "name": "erotic"}]
    porn = [{"id": 2, "name": "pornography"}]
    famous = {"voteCount": 5000}
    assert j(movie(keywords=erotic)) is None
    assert j(movie(keywords=erotic + porn)) is not None
    assert j(movie(**famous, keywords=porn)) is None  # a film about it, well known
    assert j(movie(**famous, keywords=[{"id": 3, "name": "softcore"}])) is not None  # porn-only tag: always strong
    assert j(movie(**famous, keywords=porn + erotic)) is not None


def test_junk_metadata_needs_two_signals_and_announced_films_pass():
    assert j({"title": "x"}) is not None  # nothing at all: strong
    assert j(movie(posterPath=None, runtime=None)) is None
    assert j(movie(popularity=0.1, voteCount=1)) is None
    v = j(movie(posterPath=None, runtime=None, popularity=0.1, voteCount=1))
    assert v is not None
    assert "unknown" in v.reason
    assert "no poster" in v.reason
    assert j(movie(releaseDate="2030-06-01", posterPath=None, runtime=None, popularity=0.1, voteCount=0)) is None


@pytest.mark.parametrize(
    ("name", "blocked"),
    [
        ("WWE Raw", True),
        ("AEW Dynamite", True),
        ("Impact Wrestling", True),
        ("Celebrity Wheel of Fortune", True),
        ("The Chase", True),
        ("Countdown", True),
        ("Let\u2019s Make a Deal", True),
        ("Countdown to Execution", False),
        ("Raw", False),
        ("Breaking Bad", False),
    ],
)
def test_tv_block_lists(name, blocked):
    show = {"name": name, "posterPath": "/p.jpg", "episodeRunTime": [30], "firstAirDate": "2010-01-01"}
    v = j(show, "tv", HOUSE)
    assert (v is not None and v.action == "decline") == blocked
    assert j(show, "tv") is None  # the lists are empty unless set


def test_genre_block_is_tv_only():
    show = {"name": "Evening Report", "posterPath": "/p.jpg", "episodeRunTime": [30], "firstAirDate": "2010-01-01"}
    v = j({**show, "genres": [{"id": 10763, "name": "News"}]}, "tv", HOUSE)
    assert v is not None
    assert v.action == "decline"
    assert j({**show, "genres": [{"id": 18, "name": "Drama"}]}, "tv", HOUSE) is None
    assert j(movie(genres=[{"id": 99, "name": "News"}]), "movie", HOUSE) is None
    assert j(movie(title="WWE Raw: The Movie"), "movie", HOUSE) is None


def test_garbage_input_is_tolerated():
    assert content.extract(None, "movie", "US")["adult"] is False
    assert content.extract("junk", "tv", "US")["keywords"] == []


FIXTURES = sorted((Path(__file__).parent / "fixtures" / "content").glob("*.json"))


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.stem)
def test_real_response_fixtures(path):
    """Trimmed real Seerr/TMDB responses (and a few labelled synthetic ones) and the verdict each must get."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    v = content.judge(content.extract(doc["details"], doc["kind"], "US"), NONE, date.today().isoformat())
    assert ("ok" if v is None else v.action) == doc["expect"], (v, doc["note"])


def test_apply_content_decline_hold_admin_and_4k():
    adult = content.Verdict("decline", "marked adult by TMDB")
    held = content.Verdict("hold", "rated NC-17")
    friend = {"requestedBy": {"permissions": 32}}
    admin = {"requestedBy": {"permissions": 2}}
    assert core.apply_content(friend, None) is None
    assert core.apply_content(friend, adult) == core.Decision("decline", "marked adult by TMDB")
    assert core.apply_content({**friend, "is4k": True}, adult).action == "decline"  # type: ignore[union-attr]
    assert core.apply_content(admin, adult) == core.Decision("hold", "content check: marked adult by TMDB")
    assert core.apply_content(friend, held) == core.Decision("hold", "content check: rated NC-17")
    assert core.apply_content({**friend, "is4k": True}, held).action == "wait"  # type: ignore[union-attr]
    assert not core.is_admin({"permissions": "x"})


def test_pause_has_a_resume_margin():
    assert core.paused(False, 249, 250, 50) is True
    assert core.paused(True, 299, 250, 50) is True
    assert core.paused(True, 300, 250, 50) is False
    assert core.paused(False, 250, 250, 50) is False


# ---------------------------------------------------------------- end to end, against the fake Seerr
def req(rid, tmdb, perms=32, is4k=False):
    return {
        "id": rid,
        "type": "movie",
        "is4k": is4k,
        "media": {"mediaType": "movie", "tmdbId": tmdb},
        "requestedBy": {"displayName": "Sam", "permissions": perms},
    }


def test_live_run_declines_holds_and_approves(env, fake):
    fake.movies = {2: movie(title="Bad", adult=True), 3: movie(title="Rated", releases=rel("NC-17"))}
    fake.pending = [req(1, 1), req(2, 2), req(3, 3), req(4, 2, perms=2), req(5, 2, is4k=True), req(6, 3, is4k=True)]
    assert main(["run"], {**env, **LIVE}) == 0
    posts = fake.posts()
    assert [p for p in posts if p != "/hook"] == [
        "/api/v1/request/1/approve",
        "/api/v1/request/2/decline",
        "/api/v1/request/5/decline",
    ]
    hooks = [c["body"] for c in fake.calls if c["path"] == "/hook"]
    assert sum("Declined Sam's request for Bad" in h for h in hooks) == 2
    assert sum("content check" in h for h in hooks) == 2  # 3 (rated) and 4 (an admin's adult request), told once
    fake.pending = [r for r in fake.pending if r["id"] in (3, 4, 6)]  # Seerr no longer lists decided requests
    assert main(["run"], {**env, **LIVE}) == 0
    assert sum(c["path"] == "/hook" for c in fake.calls) == 4


def test_plan_says_would_decline_and_changes_nothing(env, fake, capsys):
    fake.movies = {2: movie(adult=True)}
    fake.pending = [req(2, 2)]
    assert main(["plan"], {**env, **LIVE}) == 0
    assert "would decline request 2" in capsys.readouterr().out
    assert fake.posts() == []


def test_content_rules_off_approves_without_looking(env, fake):
    fake.movies = {2: movie(adult=True)}
    fake.pending = [req(2, 2)]
    assert main(["run"], {**env, **LIVE, "LOMBO_GATE_CONTENT_RULES": "false"}) == 0
    assert fake.posts() == ["/api/v1/request/2/approve"]
    assert not any(c["path"].startswith("/api/v1/movie/") for c in fake.calls)


def test_block_lists_come_from_settings(env, fake):
    fake.show = {**fake.show, "name": "WWE Raw"}
    fake.pending = [tv(1, [1])]
    assert main(["run"], {**env, **LIVE, "LOMBO_GATE_BLOCK_TV_NAMES": " WWE , aew"}) == 0
    assert "/api/v1/request/1/decline" in fake.posts()


def test_low_space_pauses_everything_and_resumes_with_margin(env, fake, monkeypatch, tmp_path, capsys):
    free = {"gb": 100.0}
    monkeypatch.setattr(cli, "_free_gb", lambda path: free["gb"])
    space = {**env, **LIVE, "LOMBO_GATE_SPACE_PATH": str(tmp_path), "LOMBO_GATE_MIN_FREE_GB": "250"}
    fake.movies = {2: movie(adult=True)}
    fake.pending = [req(1, 1), req(2, 2)]
    assert main(["run"], space) == 0
    assert fake.posts() == ["/hook"]  # paused: one alert, nothing approved or declined
    assert "Approvals paused" in capsys.readouterr().out
    free["gb"] = 280  # above the limit but under the margin: still paused, no new alert or log line
    assert main(["run"], space) == 0
    assert fake.posts() == ["/hook"]
    assert "Approvals paused" not in capsys.readouterr().out
    free["gb"] = 300
    assert main(["run"], space) == 0
    assert fake.posts() == ["/hook", "/hook", "/api/v1/request/1/approve", "/api/v1/request/2/decline", "/hook"]


def test_a_failed_pause_alert_still_pauses(env, fake, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "_free_gb", lambda path: 1.0)
    fake.hook_status = 500
    fake.pending = [req(1, 1)]
    space = {**env, **LIVE, "LOMBO_GATE_SPACE_PATH": str(tmp_path), "LOMBO_GATE_MIN_FREE_GB": "250"}
    assert main(["run"], space) == 1
    assert main(["run"], space) == 0  # remembered as paused: no second alert
    assert fake.posts() == ["/hook"]


def test_an_unreadable_space_path_approves_nothing(env, fake, capsys):
    fake.pending = [req(1, 1)]
    bad = {**env, **LIVE, "LOMBO_GATE_SPACE_PATH": "/nonexistent/media", "LOMBO_GATE_MIN_FREE_GB": "10"}
    assert main(["run"], bad) == 1
    assert fake.posts() == []
    assert main(["doctor"], bad) == 1
    assert "cannot read /nonexistent/media" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("extra", "name"),
    [
        ({"LOMBO_GATE_CERT_COUNTRY": "USA"}, "CERT_COUNTRY"),
        ({"LOMBO_GATE_SPACE_PATH": "/media"}, "MIN_FREE_GB"),
        ({"LOMBO_GATE_CONTENT_RULES": "maybe"}, "CONTENT_RULES"),
        ({"LOMBO_GATE_RESUME_MARGIN_GB": "-1"}, "RESUME_MARGIN_GB"),
    ],
)
def test_new_settings_are_checked(env, extra, name, capsys):
    assert main(["plan"], {**env, **extra}) == 2
    assert f"LOMBO_GATE_{name}" in capsys.readouterr().err
