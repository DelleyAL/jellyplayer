"""Pictures, banner and item pages: missing data, damaged files, server errors."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QMouseEvent, QPixmap
from PySide6.QtWidgets import QPushButton

from jellyplayer.api import JellyfinError
from jellyplayer.ui import theme, workers
from jellyplayer.ui.details import DetailsPage, SeriesPage
from jellyplayer.ui.hero import HeroBanner, hero_subtitle, hero_title, logo_ref, play_label
from jellyplayer.ui.images import ImageCache, ImageRef, backdrop_ref, poster_ref, prune, thumb_ref
from tests.fakes import FakeClient
from tests.fakes_images import fake_image
from tests.test_ui_flow import cfg_path, logged_cfg, make_window  # noqa: F401

S = 10_000_000


def failing(*_a: Any, **_k: Any) -> Any:
    raise JellyfinError("Erreur serveur 500")


@pytest.fixture
def opened(
    qapp: Any, tmp_path: Path, cfg_path: Path  # noqa: F811
) -> Iterator[tuple[Any, FakeClient]]:
    client = FakeClient()
    win = make_window(logged_cfg(), client, tmp_path)
    yield win.shell, client
    win.close()


# -- which picture ----------------------------------------------------

SERIES_POSTER = {"SeriesId": "s", "SeriesPrimaryImageTag": "st"}
OWN = {"ImageTags": {"Primary": "p"}}
PARENT_THUMB = {"ParentThumbItemId": "s", "ParentThumbImageTag": "pt"}


@pytest.mark.parametrize(("pick", "item", "expected"), [
    (poster_ref, {"Type": "Season", **SERIES_POSTER, **OWN}, ("x", "Primary", "p")),
    (poster_ref, {"Type": "Season", **SERIES_POSTER}, ("s", "Primary", "st")),
    (poster_ref, {"Type": "Episode", "SeriesId": "s", **OWN}, ("x", "Primary", "p")),
    (poster_ref, {"Type": "Movie", "ImageTags": None}, None),
    (thumb_ref, {"Type": "Movie", "ImageTags": {"Thumb": "t", "Primary": "p"}},
     ("x", "Thumb", "t")),
    (thumb_ref, {"Type": "Episode", **PARENT_THUMB}, ("s", "Thumb", "pt")),
    (thumb_ref, {"Type": "Movie", **OWN}, ("x", "Primary", "p")),
    (thumb_ref, {"Type": "Movie"}, None),
    (backdrop_ref, {"BackdropImageTags": [], "ParentBackdropItemId": "s",
                    "ParentBackdropImageTags": ["pb"]}, ("s", "Backdrop", "pb")),
    (backdrop_ref, {"BackdropImageTags": None, "ParentBackdropItemId": "s",
                    "ParentBackdropImageTags": []}, None),
    (logo_ref, {"ImageTags": {"Logo": "l"}}, ("x", "Logo", "l")),
    (logo_ref, {"ParentLogoItemId": "s", "ParentLogoImageTag": "pl"}, ("s", "Logo", "pl")),
    (logo_ref, {"ParentLogoItemId": "s"}, None),
])
def test_picture_of_an_item(pick: Any, item: dict[str, Any], expected: Any) -> None:
    ref = pick({"Id": "x", **item}, 100)
    assert (ref and (ref.item_id, ref.image_type, ref.tag)) == expected


# -- picture cache ----------------------------------------------------


def ref(name: str) -> ImageRef:
    return ImageRef(name, "Primary", "t", max_height=100)


def test_damaged_picture_file_is_removed(qapp: Any, wait_until: Any, tmp_path: Path) -> None:
    (tmp_path / f"{ref('a').key}.img").write_bytes(b"cut")
    ImageCache(lambda _r: fake_image("x"), tmp_path).get(ref("a"))
    wait_until(lambda: workers.pending_count() == 0)
    fresh = ImageCache(lambda _r: fake_image("x"), tmp_path)  # next start: downloaded again
    fresh.get(ref("a"))
    wait_until(lambda: fresh.get(ref("a")) is not None)


def test_pictures_in_memory_are_limited(qapp: Any, wait_until: Any, tmp_path: Path) -> None:
    cache = ImageCache(lambda _r: fake_image("x"), tmp_path, max_items=2)
    for name in "abc":
        cache.get(ref(name))
        wait_until(lambda: workers.pending_count() == 0)
    assert list(cache._memory) == [ref("b").key, ref("c").key]
    cache.get(ref("b"))  # used again: "c" becomes the oldest
    assert list(cache._memory) == [ref("c").key, ref("b").key]


def test_pictures_shown_even_when_the_disk_refuses(
    qapp: Any, wait_until: Any, tmp_path: Path
) -> None:
    not_a_folder = tmp_path / "file"
    not_a_folder.write_text("x")
    cache = ImageCache(lambda _r: fake_image("x"), not_a_folder)
    cache.get(ref("a"))
    wait_until(lambda: cache.get(ref("a")) is not None)


def test_no_picture_asked_without_a_reference(qapp: Any, tmp_path: Path) -> None:
    assert ImageCache(failing, tmp_path).get(None) is None


def test_prune_leftovers(tmp_path: Path) -> None:
    assert prune(tmp_path / "missing", 0) == 0
    old, recent, picture = (tmp_path / n for n in ("old.tmp", "recent.tmp", "a.img"))
    for p in (old, recent, picture):
        p.write_bytes(b"x" * 10)
    os.utime(old, (time.time() - 7200,) * 2)
    assert prune(tmp_path, 1000) == 0
    assert not old.exists() and recent.exists() and picture.exists()


# -- banner ----------------------------------------------------


@pytest.mark.parametrize(("item", "title", "subtitle"), [
    ({"Type": "Movie", "Name": "Dune", "Taglines": ["Long live"]}, "Dune", "Long live"),
    ({"Type": "Movie", "Name": None}, "", ""),
    ({"Type": "Episode", "Name": "Pilote", "SeriesName": "Dark", "ParentIndexNumber": 1,
      "IndexNumber": 2}, "Dark", "S01E02 · Pilote"),
    ({"Type": "Episode", "Name": "Pilote"}, "Pilote", "Pilote"),
    ({"Type": "Episode", "Name": None, "IndexNumber": 3}, "", "E03 · "),
])
def test_banner_words(item: dict[str, Any], title: str, subtitle: str) -> None:
    assert (hero_title(item), hero_subtitle(item)) == (title, subtitle)


@pytest.mark.parametrize(("ticks", "label"), [(0, "Lire"), (None, "Lire"), (S, "Reprendre")])
def test_banner_button(ticks: int | None, label: str) -> None:
    assert play_label({"UserData": {"PlaybackPositionTicks": ticks}}).endswith(label)


@pytest.fixture
def banner(qapp: Any, tmp_path: Path) -> Iterator[HeroBanner]:
    hero = HeroBanner(ImageCache(lambda r: fake_image(f"/{r.image_type}"), tmp_path))
    hero.resize(1200, 500)
    yield hero
    hero.close()


def titles(count: int) -> list[dict[str, Any]]:
    hashes = ["L00KTC0000", "LGF5]+Yk^6#M@-5c,1J5@[or[Q6."]
    return [{"Id": f"h{i}", "Type": "Movie", "Name": f"Film {i}", "BackdropImageTags": ["b"],
             "ImageBlurHashes": {"Backdrop": {"b": hashes[i % 2]}}} for i in range(count)]


def test_banner_needs_pictures(banner: HeroBanner) -> None:
    banner.set_items([{"Id": "x", "Type": "Movie", "Name": "Sans image"}])
    assert banner.current is None and banner.isHidden()
    banner.show_index(3)  # nothing to turn
    banner.set_items([*titles(1), {"Id": "x", "Type": "Movie"}])
    assert len(banner.items) == 1 and not banner._timer.isActive()  # alone: does not turn


def test_banner_turns_and_comes_back(banner: HeroBanner) -> None:
    banner.set_items(titles(3))
    assert banner._timer.isActive()
    banner.show_index(-1)
    assert banner.title.text() == "Film 2"
    banner.show_index(3)
    assert banner.title.text() == "Film 0"


def test_banner_stops_behind_another_page(banner: HeroBanner) -> None:
    banner.set_items(titles(2))
    banner.show()
    banner.hide()
    assert not banner._timer.isActive()
    banner.show()
    assert banner._timer.isActive()


def test_banner_dots(banner: HeroBanner) -> None:
    banner.set_items(titles(3))
    spot = banner._dot_rects()[2].center()
    banner.mousePressEvent(QMouseEvent(
        QMouseEvent.Type.MouseButtonPress, spot, spot, Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    assert banner.index == 2


def test_banner_buttons_give_the_title_shown(banner: HeroBanner) -> None:
    got: list[str] = []
    banner.play_requested.connect(lambda i: got.append("play " + i["Id"]))
    banner.info_requested.connect(lambda i: got.append("info " + i["Id"]))
    banner.play_button.click()  # empty: nothing
    banner.set_items(titles(2))
    banner.play_button.click()
    banner.show_index(1)
    banner.info_button.click()
    assert got == ["play h0", "info h1"]


def test_page_colour_slides_from_one_title_to_the_next(qapp: Any, banner: HeroBanner) -> None:
    theme.apply(qapp, "dark")
    banner.set_items(titles(2))
    first = banner.tint
    banner.show_index(1)
    banner._anim.stop()
    banner._on_fade(0.0)
    assert banner.tint == first
    banner._on_fade(0.5)
    middle = banner.tint
    banner._fade_done()
    last = banner.tint
    assert first != last
    assert min(first.red(), last.red()) <= middle.red() <= max(first.red(), last.red())


def test_banner_paints_its_picture(banner: HeroBanner, wait_until: Any) -> None:
    banner.set_items(titles(2))
    blank = banner.grab().toImage()
    assert not QPixmap.fromImage(blank).isNull()
    wait_until(lambda: banner._backdrop(0) is not None)
    assert banner.grab().toImage() != blank


# -- movie and episode page ----------------------------------------------------


def details(shell: Any, wait_until: Any, item: dict[str, Any]) -> DetailsPage:
    shell.open_item(item)
    page = shell.current
    assert isinstance(page, DetailsPage)
    wait_until(lambda: workers.pending_count() == 0)
    return page


def test_details_of_a_title_without_a_name(opened: Any, wait_until: Any) -> None:
    shell, client = opened
    client.movies[2].update(Name=None, Overview=None, Genres=None, People=None, Taglines=None)
    page = details(shell, wait_until, client.movies[2])
    assert page.title.text() == ""


def test_details_when_the_server_fails(
    opened: Any, wait_until: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell, client = opened
    monkeypatch.setattr(client, "item", failing)
    page = details(shell, wait_until, client.movies[2])
    assert "Erreur serveur 500" in page.message.text()
    assert "Pistes indisponibles" in page.tracks_status.text()
    asked: list[Any] = []
    monkeypatch.setattr(shell.session, "play", lambda r: asked.append(r) or True)
    page.play_button.click()  # still playable, with automatic tracks
    assert asked[0].auto_tracks and asked[0].media_source_id is None


def two_versions(client: FakeClient, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    sources = [
        {"Id": "hd", "Name": "1080p", "Size": 2 * 1024**3, "MediaStreams": [
            {"Index": 1, "Type": "Audio", "Language": "eng"}]},
        {"Id": "uhd", "Name": "4K", "MediaStreams": [
            {"Index": 1, "Type": "Audio", "Language": "eng"},
            {"Index": 2, "Type": "Audio", "Language": "fre"}]},
    ]
    movie = {**client.movies[2], "MediaSources": sources}
    monkeypatch.setattr(client, "item", lambda _id: dict(movie))
    return movie


def test_choice_between_two_versions(
    opened: Any, wait_until: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell, client = opened
    page = details(shell, wait_until, two_versions(client, monkeypatch))
    assert not page.source_combo.isHidden() and page.source_combo.itemText(0) == "1080p (2.0 Gio)"
    assert page.audio_combo.count() == 1 and not page.audio_combo.isEnabled()
    page.source_combo.setCurrentIndex(1)
    assert page.audio_combo.count() == 2 and page.audio_combo.isEnabled()
    page.audio_combo.setCurrentIndex(page.audio_combo.findData(2))
    asked: list[Any] = []
    monkeypatch.setattr(shell.session, "play", lambda r: asked.append(r) or True)
    page.play_button.click()
    assert (asked[0].media_source_id, asked[0].audio_index, asked[0].subtitle_index) == (
        "uhd", 2, None)


def test_choice_is_kept_when_the_page_is_completed(
    opened: Any, wait_until: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell, client = opened
    page = details(shell, wait_until, two_versions(client, monkeypatch))
    page.source_combo.setCurrentIndex(1)
    page.audio_combo.setCurrentIndex(page.audio_combo.findData(2))
    page._load_full()
    wait_until(lambda: workers.pending_count() == 0)
    assert page._current_choice() == ("uhd", {"audio": 2})
    assert page.audio_combo.currentData() == 2


def test_episode_page_starts_with_the_tracks_kept_for_the_series(
    opened: Any, wait_until: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell, client = opened
    episode = client.episodes_by_season[f"{client.series[0]['Id']}-season2"][1]
    client.tracks[episode["SeriesId"]] = {
        "audio": {"Language": "eng"}, "subtitle": {"Language": "fre"}}
    page = details(shell, wait_until, episode)
    assert (page.audio_combo.currentData(), page.subtitle_combo.currentData()) == (3, 0)
    asked: list[Any] = []
    monkeypatch.setattr(shell.session, "play", lambda r: asked.append(r) or True)
    page.play_button.click()
    page.subtitle_combo.setCurrentIndex(0)
    page.play_button.click()
    assert [(r.subtitle_index, r.picked) for r in asked] == [(0, ()), (4, ("subtitle",))]
    # changed while watching (here, or on another device): the page follows
    client.tracks[episode["SeriesId"]] = {"audio": {"Language": "fre"}, "subtitle": None}
    page.refresh()
    wait_until(lambda: workers.pending_count() == 0)
    assert (page.audio_combo.currentData(), page.subtitle_combo.currentData()) == (2, 4)


def test_subtitles_follow_the_audio_on_the_page(
    opened: Any, wait_until: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell, client = opened
    page = details(shell, wait_until, client.movies[2])
    asked: list[Any] = []
    monkeypatch.setattr(shell.session, "play", lambda r: asked.append(r) or True)

    def pick(combo: Any, index: int | None) -> None:
        combo.setCurrentIndex(0 if index is None else combo.findData(index))
        page.play_button.click()

    pick(page.audio_combo, 2)
    assert page.subtitle_combo.currentText() == "Aucun"
    pick(page.subtitle_combo, 0)  # everything in French
    pick(page.audio_combo, 3)
    pick(page.subtitle_combo, None)
    pick(page.audio_combo, 2)
    assert [(r.audio_index, r.subtitle_index) for r in asked] == [
        (2, 4), (2, 0), (3, 0), (3, 4), (2, 4)]
    assert asked[0].picked == ("audio",)  # the subtitles only followed
    assert asked[1].picked == ("audio", "subtitle")


def test_title_without_any_file(
    opened: Any, wait_until: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell, client = opened
    monkeypatch.setattr(client, "item", lambda _id: {**client.movies[2], "MediaSources": []})
    monkeypatch.setattr(client, "playback_info",
                        lambda _id: type("Info", (), {"media_sources": []})())
    page = details(shell, wait_until, client.movies[2])
    assert "Aucune source" in page.tracks_status.text() and page._source() is None


@pytest.mark.parametrize(("played", "seconds", "start"), [
    (False, 600, 600.0), (True, 600, 0.0), (False, 0, 0.0),
])
def test_play_button_start(
    opened: Any, wait_until: Any, monkeypatch: pytest.MonkeyPatch, played: bool, seconds: int,
    start: float,
) -> None:
    shell, client = opened
    client.movies[2]["UserData"] = {"Played": played, "PlaybackPositionTicks": seconds * S}
    page = details(shell, wait_until, client.movies[2])
    asked: list[Any] = []
    monkeypatch.setattr(shell.session, "play", lambda r: asked.append(r.start) or True)
    page.play_button.click()
    page.restart_button.click()
    assert asked == [start, 0.0]
    assert page.restart_button.isHidden() is (start == 0.0)


def test_only_one_playback_at_a_time(
    opened: Any, wait_until: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell, client = opened
    page = details(shell, wait_until, client.movies[2])
    monkeypatch.setattr(shell.session, "play", lambda _r: False)
    page.play_button.click()
    assert page.message.text() == "Une lecture est déjà en cours."
    monkeypatch.setattr(shell.session, "play", lambda _r: True)
    page.play_button.click()
    assert page.message.text() == ""


def test_seen_button_after_an_error(
    opened: Any, wait_until: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell, client = opened
    page = details(shell, wait_until, client.movies[2])
    monkeypatch.setattr(client, "set_played", failing)
    page.played_button.click()
    wait_until(lambda: "Erreur serveur 500" in page.message.text())
    assert page.played_button.isEnabled() and "Marquer comme vu" in page.played_button.text()


def test_trailers_one_starts_several_ask(
    opened: Any, wait_until: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell, client = opened
    asked: list[Any] = []
    monkeypatch.setattr(shell.session, "play", lambda r: asked.append(r.trailer_url) or True)
    page = details(shell, wait_until, client.movies[2])
    page.trailer_button.click()
    assert asked == ["https://www.youtube.com/watch?v=t3"]
    client.movies[3]["RemoteTrailers"] = [{"Name": "A", "Url": "a"}, {"Name": "B VF", "Url": "b"}]
    page = details(shell, wait_until, client.movies[3])
    assert [a.text() for a in page.trailer_menu.actions()] == ["B VF", "A"]
    page.trailer_menu.actions()[1].trigger()
    assert asked[1:] == ["a"]
    client.movies[4]["RemoteTrailers"] = []
    assert details(shell, wait_until, client.movies[4]).trailer_button.isHidden()


def test_genre_opens_its_titles(opened: Any, wait_until: Any) -> None:
    shell, client = opened
    page = details(shell, wait_until, client.movies[2])
    chip = next(b for b in page.genres.findChildren(QPushButton) if b.text() == "Aventure")
    chip.click()
    assert shell.current is not page and shell.current.genres == ["Aventure"]


# -- series page ----------------------------------------------------


def series(shell: Any, wait_until: Any, item: dict[str, Any]) -> SeriesPage:
    shell.open_item(item)
    page = shell.current
    assert isinstance(page, SeriesPage)
    wait_until(lambda: workers.pending_count() == 0)
    return page


def test_series_without_seasons(
    opened: Any, wait_until: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell, client = opened
    monkeypatch.setattr(client, "seasons", lambda _id: [])
    monkeypatch.setattr(client, "next_up", lambda **_k: [])
    page = series(shell, wait_until, client.series[0])
    assert page.episodes_status.text() == "Aucun épisode."
    assert page.tabs.isHidden() and page.next_button.isHidden()


def test_series_when_the_server_fails(
    opened: Any, wait_until: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell, client = opened
    monkeypatch.setattr(client, "seasons", failing)
    page = series(shell, wait_until, client.series[0])
    assert "Impossible de charger les saisons" in page.episodes_status.text()
    assert "Erreur serveur 500" in page.message.text()


def test_series_opens_on_the_season_asked(opened: Any, wait_until: Any) -> None:
    shell, client = opened
    first = client.seasons(client.series[0]["Id"])[0]
    page = series(shell, wait_until, first)  # a season card opens its series
    assert page.item["Id"] == client.series[0]["Id"] and page.tabs.currentIndex() == 0
    assert all(e["ParentIndexNumber"] == 1 for e in page.model.items)
    page.tabs.setCurrentIndex(1)
    wait_until(lambda: page.model.items[0]["ParentIndexNumber"] == 2)


def test_series_seen_button_after_an_error(
    opened: Any, wait_until: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell, client = opened
    page = series(shell, wait_until, client.series[0])
    monkeypatch.setattr(client, "set_played", failing)
    page.played_button.click()
    wait_until(lambda: "Erreur serveur 500" in page.message.text())
    assert page.played_button.isEnabled()
