import threading
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QWidget

from jellyplayer.ui import workers
from jellyplayer.ui.images import ImageCache, ImageRef, backdrop_ref, poster_ref, prune, thumb_ref


def png_bytes(w: int = 20, h: int = 30) -> bytes:
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(QColor("red"))
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(data.data())


# -- workers ------------------------------------------------------------------------


def test_run_delivers_result_in_ui_thread(qapp, wait_until) -> None:
    ui_thread = threading.get_ident()
    seen: dict[str, object] = {}

    def work() -> int:
        seen["worker"] = threading.get_ident()
        return 42

    def done(result: int) -> None:
        seen["result"] = result
        seen["callback"] = threading.get_ident()

    workers.run(work, done)
    wait_until(lambda: "result" in seen)
    assert seen["result"] == 42
    assert seen["worker"] != ui_thread
    assert seen["callback"] == ui_thread


def test_run_delivers_errors(qapp, wait_until) -> None:
    errors: list[Exception] = []

    def boom() -> None:
        raise ValueError("x")

    workers.run(boom, on_error=errors.append)
    wait_until(lambda: bool(errors))
    assert isinstance(errors[0], ValueError)


def test_run_skips_callbacks_of_deleted_owner(qapp, wait_until) -> None:
    owner = QWidget()
    gate = threading.Event()
    called: list[object] = []
    workers.run(lambda: gate.wait(2) and 1, called.append, owner=owner)
    owner.deleteLater()
    qapp.processEvents()
    from PySide6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gate.set()
    wait_until(lambda: workers.pending_count() == 0)
    assert called == []


# -- image refs ---------------------------------------------------------------------


def test_poster_ref_uses_series_poster_for_episodes() -> None:
    ep = {
        "Id": "e1",
        "Type": "Episode",
        "SeriesId": "s1",
        "SeriesPrimaryImageTag": "st",
        "ImageTags": {"Primary": "et"},
    }
    assert poster_ref(ep, 450) == ImageRef("s1", "Primary", "st", max_height=450)
    movie = {"Id": "m1", "Type": "Movie", "ImageTags": {"Primary": "mt"}}
    assert poster_ref(movie, 450) == ImageRef("m1", "Primary", "mt", max_height=450)
    assert poster_ref({"Id": "x", "Type": "Movie"}, 450) is None


def test_thumb_ref_prefers_episode_still_then_backdrop() -> None:
    ep = {"Id": "e1", "Type": "Episode", "ImageTags": {"Primary": "et"}}
    assert thumb_ref(ep, 512) == ImageRef("e1", "Primary", "et", max_width=512)
    movie = {
        "Id": "m1",
        "Type": "Movie",
        "ImageTags": {"Primary": "mt"},
        "BackdropImageTags": ["b0", "b1"],
    }
    assert thumb_ref(movie, 512) == ImageRef("m1", "Backdrop", "b0", max_width=512)
    ep_no_still = {
        "Id": "e2",
        "Type": "Episode",
        "ParentBackdropItemId": "s1",
        "ParentBackdropImageTags": ["pb"],
    }
    assert thumb_ref(ep_no_still, 512) == ImageRef("s1", "Backdrop", "pb", max_width=512)
    assert backdrop_ref({"Id": "z"}, 512) is None


def test_image_ref_key_is_filename_safe() -> None:
    key = ImageRef("a/b", "Primary", "t:a\\g", max_height=10).key
    assert "/" not in key and "\\" not in key and ":" not in key


# -- image cache --------------------------------------------------------------------


def test_image_cache_downloads_once_then_uses_disk(qapp, wait_until, tmp_path: Path) -> None:
    calls: list[ImageRef] = []

    def fetch(ref: ImageRef) -> bytes:
        calls.append(ref)
        return png_bytes()

    ref = ImageRef("i1", "Primary", "t1", max_height=450)
    cache = ImageCache(fetch, tmp_path)
    loaded: list[str] = []
    cache.loaded.connect(loaded.append)
    assert cache.get(ref) is None
    assert cache.get(ref) is None  # second request while loading: no duplicate download
    wait_until(lambda: loaded == [ref.key])
    pix = cache.get(ref)
    assert pix is not None and pix.width() == 20
    assert len(calls) == 1
    assert (tmp_path / f"{ref.key}.img").exists()

    fresh = ImageCache(fetch, tmp_path)  # new session: served from disk
    fresh_loaded: list[str] = []
    fresh.loaded.connect(fresh_loaded.append)
    fresh.get(ref)
    wait_until(lambda: bool(fresh_loaded))
    assert len(calls) == 1


def test_image_cache_failure_is_not_retried(qapp, wait_until, tmp_path: Path) -> None:
    calls: list[int] = []

    def fetch(_ref: ImageRef) -> bytes:
        calls.append(1)
        return b"not an image"

    cache = ImageCache(fetch, tmp_path)
    ref = ImageRef("i1", "Primary", "t1", max_height=10)
    cache.get(ref)
    wait_until(lambda: workers.pending_count() == 0)
    assert cache.get(ref) is None
    wait_until(lambda: workers.pending_count() == 0)
    assert calls == [1]
    assert not (tmp_path / f"{ref.key}.img").exists()


def test_prune_removes_oldest_files(tmp_path: Path) -> None:
    import os

    for i in range(4):
        p = tmp_path / f"{i}.img"
        p.write_bytes(b"x" * 100)
        os.utime(p, (1000 + i, 1000 + i))
    assert prune(tmp_path, 250) == 2
    assert sorted(p.name for p in tmp_path.iterdir()) == ["2.img", "3.img"]
