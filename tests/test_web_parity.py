"""The PC app and the web app (phone, tablet, TV) must name, choose and compute the same.

The rules exist twice, in Python and in JavaScript: random items and track lists go through
both, and the results must be equal. Needs Node.js (skipped without it).
"""

from __future__ import annotations

import json
import random
import shutil
import subprocess
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from jellyplayer import catalogue, seerr, tracks
from jellyplayer.ui import labels

NODE = shutil.which("node")
SCRIPT = Path(__file__).with_name("web_parity.mjs")
CASES = 400
S = 10_000_000

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js absent")

LANGS = ["fre", "fra", "fr", "eng", "en", "jpn", "ger", "spa", "por", "rus", "kor", "chi", "und",
         "", None, "FRE", "xyz"]
TITLES = ["", None, "VFF", "VFQ", "Forced", "Français (forcé)", "SDH", "English (CC)", "[CC]",
          "Accent", "Commentary by the director", "Commentaires", "Brazilian", "Latin America",
          "Full", "Signs & Songs", "Hearing impaired [HI]", "France", "Canadien"]
CODECS = ["subrip", "ass", "pgssub", "dvdsub", "PGSSUB", None]
NOW = datetime(2026, 12, 28, 23, 30)


def js(calls: list[tuple[str, list[Any]]]) -> list[Any]:
    done = subprocess.run(
        [str(NODE), str(SCRIPT)], input=json.dumps(calls), capture_output=True, text=True,
        encoding="utf-8", timeout=60, check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def maybe(rng: random.Random, out: dict[str, Any], key: str, values: list[Any]) -> None:
    if rng.random() < 0.7:
        out[key] = rng.choice(values)


def make_item(rng: random.Random) -> dict[str, Any]:
    kinds = ["Movie", "Series", "Season", "Episode", "Actor", "Director", "Video"]
    item: dict[str, Any] = {"Id": str(rng.randrange(9)), "Type": rng.choice(kinds)}
    seconds = [0, 1, 29, 30, 59, 90, 150, 1429, 3599, 3600, 5370, 5400, 9000, rng.randrange(20000)]
    maybe(rng, item, "Name", ["Dune", "", None, "Éminence"])
    maybe(rng, item, "SeriesName", ["Dark", "", None])
    maybe(rng, item, "Role", ["Héros", "", None])
    maybe(rng, item, "ParentIndexNumber", [0, 1, 12, None])
    maybe(rng, item, "IndexNumber", [0, 1, 9, 110, None])
    maybe(rng, item, "ProductionYear", [1980, 2024, None])
    maybe(rng, item, "EndDate", ["2024-05-01T00:00:00Z", "2025-01-01", "", None])
    maybe(rng, item, "Status", ["Continuing", "Ended", None])
    maybe(rng, item, "RunTimeTicks", [s * S for s in seconds] + [None])
    maybe(rng, item, "CommunityRating", [7.25, 7.35, 8.05, 6, 0, None, round(rng.random() * 10, 3)])
    maybe(rng, item, "CriticRating", [0, 87, 62.5, 63.5, 100, None])
    maybe(rng, item, "OfficialRating", ["CH-16", "PG", "", None])
    maybe(rng, item, "Taglines", [[], ["", "Accroche"], None])
    maybe(rng, item, "RemoteTrailers", [
        None, [], [{"Name": "Trailer", "Url": "a"}, {"Name": "Teaser VF", "Url": "b"},
                   {"Name": "Copie", "Url": "a"}, {"Name": None, "Url": "c"}, {"Name": "x"}],
    ])
    maybe(rng, item, "People", [
        None, [{"Name": "A", "Type": "Actor"}, {"Name": "B", "Type": "Director"},
               {"Name": "B", "Type": "Director"}, {"Name": None, "Type": "Director"},
               {"Name": "G", "Type": "GuestStar"}],
    ])
    if rng.random() < 0.8:
        data: dict[str, Any] = {}
        maybe(rng, data, "Played", [True, False])
        maybe(rng, data, "IsFavorite", [True, False, None])
        maybe(rng, data, "PlayedPercentage", [None, 0, 12.5, 99.99, 100, 130])
        maybe(rng, data, "PlaybackPositionTicks", [s * S for s in seconds] + [None])
        maybe(rng, data, "UnplayedItemCount", [0, 3, None])
        item["UserData"] = data
    alphabet = labels._B83
    if rng.random() < 0.6:
        item["ImageBlurHashes"] = {
            kind: {"tag": "".join(rng.choices(alphabet, k=rng.choice([4, 6, 28])))}
            for kind in rng.sample(["Backdrop", "Primary", "Thumb", "Logo"], 2)
        }
    return item


def make_source(rng: random.Random) -> dict[str, Any]:
    streams: list[dict[str, Any]] = []
    for index in range(rng.randrange(1, 13)):
        kind = rng.choice(["Audio", "Audio", "Subtitle", "Subtitle", "Video"])
        s: dict[str, Any] = {"Index": index, "Type": kind}
        maybe(rng, s, "Language", LANGS)
        maybe(rng, s, "Title", TITLES)
        maybe(rng, s, "IsDefault", [True, False, False])
        if kind == "Audio":
            maybe(rng, s, "Codec", ["dts", "truehd", "aac", "DTS", None])
            maybe(rng, s, "Profile", ["DTS-HD MA", "Dolby TrueHD + Dolby Atmos", "LC", None])
            maybe(rng, s, "Channels", [1, 2, 6, 8, None])
            maybe(rng, s, "ChannelLayout", ["5.1(side)", "stereo", "7.1", "mono", None])
            maybe(rng, s, "IsOriginal", [True, False, False, False])
        elif kind == "Subtitle":
            maybe(rng, s, "Codec", CODECS)
            maybe(rng, s, "IsForced", [True, False, False])
            maybe(rng, s, "IsHearingImpaired", [True, False, False])
            maybe(rng, s, "IsExternal", [True, False])
        else:
            maybe(rng, s, "Width", [640, 1280, 1920, 3840, None])
            maybe(rng, s, "Height", [480, 720, 804, 1080, 2160, None])
            maybe(rng, s, "Codec", ["hevc", "h264", "AV1", "vp9", "mpeg2video", None])
            maybe(rng, s, "BitDepth", [8, 10, None])
            maybe(rng, s, "VideoRangeType",
                  ["SDR", "HDR10", "HDR10Plus", "HLG", "DOVI", "DOVIWithHDR10", "Unknown", None])
            maybe(rng, s, "VideoRange", ["SDR", "HDR", None])
        streams.append(s)
    return {"MediaStreams": streams}


def rgb_text(rgb: tuple[int, int, int] | None) -> str:
    return f"rgb({rgb[0]}, {rgb[1]}, {rgb[2]})" if rgb else ""


def options(pairs: list[tuple[str, int | None]]) -> list[list[Any]]:
    return [list(p) for p in pairs]


ItemCase = tuple[str, Callable[[dict[str, Any]], Any]]
ITEM_FUNCTIONS: list[ItemCase] = [
    ("episodeCode", labels.episode_code),
    ("seriesYears", labels.series_years),
    ("cardTitle", labels.card_title),
    ("cardSubtitle", labels.card_subtitle),
    ("progress", labels.progress),
    ("isPlayed", labels.is_played),
    ("isFavorite", labels.is_favorite),
    ("unplayedCount", labels.unplayed_count),
    ("resumeSeconds", labels.resume_seconds),
    ("remainingLabel", labels.remaining_label),
    ("clockLabel", labels.clock_label),
    ("ratingBadge", labels.rating_badge),
    ("ratings", labels.ratings),
    ("tagline", labels.tagline),
    ("metaLine", labels.meta_line),
    ("playbackTitle", labels.playback_title),
    ("cast", labels.cast),
    ("itemTint", lambda i: rgb_text(labels.item_tint(i))),
]


@pytest.mark.parametrize(("name", "python"), ITEM_FUNCTIONS, ids=[n for n, _ in ITEM_FUNCTIONS])
def test_items_are_described_the_same(name: str, python: Callable[..., Any]) -> None:
    rng = random.Random(name)
    items = [make_item(rng) for _ in range(CASES)]
    for item, web in zip(items, js([(name, [i]) for i in items]), strict=True):
        assert python(item) == web, item


@pytest.mark.parametrize(("name", "python"), [("cardTitle", labels.card_title),
                                              ("cardSubtitle", labels.card_subtitle)])
def test_season_cards_are_the_same(name: str, python: Callable[..., Any]) -> None:
    rng = random.Random(name)
    items = [make_item(rng) for _ in range(CASES)]
    for item, web in zip(items, js([(name, [i, "season"]) for i in items]), strict=True):
        assert python(item, "season") == web, item


@pytest.mark.parametrize("name", ["fmtTime", "fmtClock", "fmtRuntime"])
def test_times_are_the_same(name: str) -> None:
    python = {"fmtTime": labels.fmt_time, "fmtClock": labels.fmt_clock,
              "fmtRuntime": labels.fmt_runtime}[name]
    values = [0, 1, 59, 60, 61, 599, 3599, 3600, 3661, 36000, *range(0, 9000, 30)]
    if name == "fmtRuntime":
        values = [v * S for v in values]
    for value, web in zip(values, js([(name, [v]) for v in values]), strict=True):
        assert python(value) == web, value


def test_end_time_is_the_same() -> None:
    rng = random.Random(5)
    items = [make_item(rng) for _ in range(CASES)]
    starts = [rng.choice([0, 30, 1800]) for _ in items]
    web = js([("endsAt", [i, s, NOW.isoformat()]) for i, s in zip(items, starts, strict=True)])
    assert [labels.ends_at(i, s, NOW) for i, s in zip(items, starts, strict=True)] == web


def test_trailers_and_crew_are_the_same() -> None:
    rng = random.Random(6)
    items = [make_item(rng) for _ in range(CASES)]
    web = js([("trailers", [i]) for i in items])
    assert [labels.trailers(i) for i in items] == [[(t["name"], t["url"]) for t in w] for w in web]
    crew = js([("peopleLine", [i, ["Director"]]) for i in items])
    assert [labels.people_line(i, ("Director",)) for i in items] == crew


def test_audio_names_and_order_are_the_same() -> None:
    rng = random.Random(1)
    sources = [make_source(rng) for _ in range(CASES)]
    for source, web in zip(sources, js([("audioOptions", [s]) for s in sources]), strict=True):
        assert options(labels.audio_options(source)) == [[o["label"], o["index"]] for o in web], (
            source
        )


def test_subtitle_names_and_order_are_the_same() -> None:
    rng = random.Random(2)
    sources = [make_source(rng) for _ in range(CASES)]
    for source, web in zip(sources, js([("subtitleOptions", [s]) for s in sources]), strict=True):
        assert options(labels.subtitle_options(source)) == [
            [o["label"], o["index"]] for o in web
        ], source
        assert labels.secondary_subtitles(source) == {o["index"] for o in web if o["secondary"]}


def test_kept_subtitles_are_the_same() -> None:
    rng = random.Random(4)
    lists = [make_source(rng)["MediaStreams"] for _ in range(CASES)]
    args = [[s, rng.choice([None, rng.randrange(len(s))])] for s in lists]
    for a, web in zip(args, js([("subtitleMemo", a) for a in args]), strict=True):
        assert tracks.subtitle_memo(*a) == web, a


@pytest.mark.parametrize("pref", ["vf", "vo"])
@pytest.mark.parametrize("subtitles", ["auto", "none"])
def test_chosen_tracks_are_the_same(pref: str, subtitles: str) -> None:
    rng = random.Random(pref + subtitles)
    lists = [make_source(rng)["MediaStreams"] for _ in range(CASES)]
    web = js([("chooseStreams", [s, pref, subtitles]) for s in lists])
    for streams, chosen in zip(lists, web, strict=True):
        assert list(tracks.choose_streams(streams, pref, subtitles)) == chosen, streams


@pytest.mark.parametrize("pref", ["vf", "vo"])
def test_language_kept_from_the_previous_episode_is_the_same(pref: str) -> None:
    rng = random.Random(pref + "like")
    lists = [make_source(rng)["MediaStreams"] for _ in range(CASES)]
    likes = [rng.choice(rng.choice(lists) or [None]) for _ in lists]
    kept: list[dict[str, Any]] = []
    for like in likes:
        index = (like or {}).get("Index")
        memo = tracks.memo([like] if like else [], index)
        assert js([("memo", [[like] if like else [], index])]) == [memo] if len(kept) < 5 else True
        kept.append(rng.choice([{"audio": memo or {}}, {"subtitle": memo},
                                {"audio": memo or {}, "subtitle": memo}]))
    calls = [("chooseStreams", [s, pref, "auto", k]) for s, k in zip(lists, kept, strict=True)]
    for streams, k, chosen in zip(lists, kept, js(calls), strict=True):
        assert list(tracks.choose_streams(streams, pref, "auto", k)) == chosen, (streams, k)


def test_file_details_are_the_same() -> None:
    rng = random.Random(3)
    sources = [make_source(rng) for _ in range(CASES)]
    for source, web in zip(sources, js([("techChips", [s]) for s in sources]), strict=True):
        assert labels.tech_chips(source) == web, source


def test_next_episode_is_the_same() -> None:
    rng = random.Random(4)
    lists = [[{"Id": str(n), "ParentIndexNumber": rng.choice([0, 1, 2, None])}
              for n in range(rng.randrange(1, 8))] for _ in range(CASES)]
    currents = [str(rng.randrange(8)) for _ in lists]
    web = js([("nextEpisode", [e, c]) for e, c in zip(lists, currents, strict=True)])
    assert [labels.next_episode(e, c) for e, c in zip(lists, currents, strict=True)] == web


def test_home_rows_are_the_same() -> None:
    assert labels.HOME_ROWS == [(r["id"], r["label"]) for r in js([("homeRows", [None])])[0]]
    rng = random.Random(7)
    ids = [row_id for row_id, _ in labels.HOME_ROWS] + ["gone"]
    saved: list[Any] = ["broken", {}, [None, 3], [{"id": "genres"}, {"id": "genres", "on": False}]]
    saved += [[{"id": rng.choice(ids), "on": rng.choice([True, False, None])}
               for _ in range(rng.randrange(9))] for _ in range(CASES)]
    for rows, web in zip(saved, js([("homeRows", [r]) for r in saved]), strict=True):
        assert labels.home_rows(rows) == [(r["id"], r["on"]) for r in web], rows


def test_states_of_the_requests_are_the_same() -> None:
    rng = random.Random(8)
    status = [None, 1, 2, 3, 4, 5, 6, 7]

    def request() -> dict[str, Any]:
        out: dict[str, Any] = {"status": rng.choice([1, 2, 3, 4, 5]),
                               "seasons": [{"seasonNumber": rng.randrange(5)}
                                           for _ in range(rng.randrange(4))]}
        maybe(rng, out, "requestedBy", [None, {}, {"displayName": "Léa"}, {"username": "sam"},
                                        {"displayName": "", "username": "sam"}])
        return out

    titles = []
    for _ in range(CASES):
        info: dict[str, Any] = {"status": rng.choice(status)}
        maybe(rng, info, "requests", [None, [], [request() for _ in range(3)], [request()]])
        maybe(rng, info, "downloadStatus", [None, [], [
            {"size": rng.choice([0, 200, 1000]), "sizeLeft": rng.randrange(200)}
            for _ in range(rng.randrange(4))]])
        maybe(rng, info, "seasons", [None, [{"seasonNumber": rng.randrange(5),
                                            "status": rng.choice(status)} for _ in range(3)]])
        title: dict[str, Any] = {"seasons": [{"seasonNumber": n, "episodeCount": n * 3}
                                             for n in range(5)]}
        maybe(rng, title, "mediaInfo", [None, info])
        titles.append(title)
    infos = [t.get("mediaInfo") for t in titles]
    assert [seerr.state_of(i) for i in infos] == js([("stateOf", [i]) for i in infos])
    assert [seerr.seasons_of(t) for t in titles] == js([("seasonsOf", [t]) for t in titles])
    requests = [r for i in infos if i for r in i.get("requests") or []]
    kinds = [rng.choice(["movie", "tv"]) for _ in requests]
    pairs = list(zip(requests, kinds, strict=True))
    assert [seerr.asked_by(r) for r in requests] == js([("askedBy", [r]) for r in requests])
    assert [seerr.asked_for(r, k) for r, k in pairs] == js([("askedFor", [r, k]) for r, k in pairs])
    rights = [{"permissions": n} for n in range(64)] + [{}]
    assert [seerr.decides(m) for m in rights] == js([("decides", [m]) for m in rights])


@pytest.mark.parametrize("pref", ["vf", "vo"])
def test_commentary_is_never_chosen_when_the_film_has_another_track(pref: str) -> None:
    def audio(index: int, title: str, **extra: Any) -> dict[str, Any]:
        return {"Index": index, "Type": "Audio", "Language": "fre", "Title": title, **extra}

    streams = [audio(1, "Commentaires du réalisateur"), audio(2, "VFF"),
               {"Index": 3, "Type": "Subtitle", "Language": "fre", "Title": "Commentary"},
               {"Index": 4, "Type": "Subtitle", "Language": "fre", "Title": "Full"}]
    assert tracks.choose_audio(streams, pref) == 2
    assert js([("chooseAudio", [streams, pref])]) == [2]
    english = [{"Index": 0, "Type": "Audio", "Language": "eng"}, *streams[2:]]
    assert tracks.choose_streams(english, pref) == (0, 4)
    assert js([("chooseStreams", [english, pref])]) == [[0, 4]]


def test_categories_are_the_same() -> None:
    names = ["ROWS", "STUDIOS", "NETWORKS"]
    lists = json.loads(json.dumps([getattr(catalogue, n) for n in names]))
    assert lists == js([("catalogue", [n]) for n in names])
    keys = [key for key, _ in catalogue.ROWS]
    assert [seerr.is_tiles(k) for k in keys] == js([("isTiles", [k]) for k in keys])
    genres = [{"id": 1, "name": "A", "backdrops": ["/1", "/2"]}, {"id": 2, "name": "B"},
              {"id": 3, "name": "C", "backdrops": ["/1", "/2"]},
              {"id": 4, "name": "D", "backdrops": ["/1"]}]
    for key in ("genreslider/movie", "genreslider/tv"):
        assert [seerr.genre_tiles(key, genres)] == js([("genreTiles", [key, genres])])
    for key in ("studios", "networks"):
        assert [seerr.company_tiles(key)] == js([("companyTiles", [key])])
    answers = [{}, {"genre": {"name": "Drame"}}, {"studio": {"name": "Pixar"}},
               {"network": {"name": "HBO"}}, {"genre": None, "studio": None}]
    pairs = [(a, k) for a in answers for k in ("movies/genre/1", "tv/genre/1")]
    names = [seerr.category_name(a, k) for a, k in pairs]
    assert names == js([("categoryName", [a, k]) for a, k in pairs])
