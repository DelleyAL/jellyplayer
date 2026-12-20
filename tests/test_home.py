"""Home page discovery data (banner, « Parce que vous avez regardé », genres)."""

from __future__ import annotations

import random

from jellyplayer.ui.home import because_watched, genre_rows, hero_items, pick_genres
from tests.fakes import FakeClient


def test_hero_items_are_unwatched_titles_with_a_backdrop() -> None:
    client = FakeClient()
    items = hero_items(client)
    assert items and all(not i["UserData"].get("Played") for i in items)
    assert all(i["Type"] in ("Movie", "Series") for i in items)
    query = [c for c in client.calls if c[0] == "items"][-1][1][1]
    assert query["filters"] == ["IsUnplayed"] and query["image_types"] == ["Backdrop"]
    assert query["sort_by"] == ["Random"]


def test_because_watched_uses_the_last_watched_title() -> None:
    client = FakeClient()
    name, items = because_watched(client) or ("", [])
    assert name == "Blade Runner 2049"  # the only movie marked played
    assert items and all(i["Id"] != client.movies[1]["Id"] for i in items)


def test_because_watched_none_without_history() -> None:
    client = FakeClient()
    for m in client.movies:
        m["UserData"]["Played"] = False
    assert because_watched(client) is None


def test_pick_genres_among_the_best_stocked() -> None:
    titles = [{"Genres": ["Action", "Drame"]}] * 5 + [{"Genres": ["Rare"]}] * 2
    picked = pick_genres(titles, random.Random(1), count=4)
    assert sorted(picked) == ["Action", "Drame"]  # « Rare » has too few titles


def test_genre_rows_put_unwatched_first() -> None:
    client = FakeClient()
    rows = genre_rows(client, random.Random(3))
    genres = [g for g, _ in rows]
    assert set(genres) <= {"Science-fiction", "Aventure", "Drame"} and genres
    for _genre, items in rows:
        played = [bool(i["UserData"].get("Played")) for i in items]
        assert played == sorted(played)
