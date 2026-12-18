"""Run blocking work (HTTP, disk) off the UI thread and deliver results back to it.

`run(fn, on_done, on_error, owner)` executes `fn()` in a QThreadPool. The result (or the
exception) comes back through Qt Signals of a relay QObject living in the UI thread, so
the callbacks always run in the UI thread. If `owner` (a widget) was deleted meanwhile,
the callbacks are skipped.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import shiboken6
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

log = logging.getLogger(__name__)

_pending: set[_Relay] = set()
_image_pool: QThreadPool | None = None


def api_pool() -> QThreadPool:
    return QThreadPool.globalInstance()


def image_pool() -> QThreadPool:
    """Separate pool so that poster downloads never delay API calls."""
    global _image_pool
    if _image_pool is None:
        _image_pool = QThreadPool()
        _image_pool.setMaxThreadCount(4)
    return _image_pool


class _Relay(QObject):
    done = Signal(object)
    failed = Signal(object)

    def __init__(
        self,
        owner: QObject | None,
        on_done: Callable[[Any], None] | None,
        on_error: Callable[[Exception], None] | None,
    ) -> None:
        super().__init__()  # created in the UI thread -> slots run in the UI thread
        self._owner = owner
        self._on_done = on_done
        self._on_error = on_error
        self.done.connect(self._deliver_done)
        self.failed.connect(self._deliver_failed)

    def _alive(self) -> bool:
        return self._owner is None or shiboken6.isValid(self._owner)

    @Slot(object)
    def _deliver_done(self, result: Any) -> None:
        _pending.discard(self)
        if self._alive() and self._on_done is not None:
            self._on_done(result)

    @Slot(object)
    def _deliver_failed(self, exc: Exception) -> None:
        _pending.discard(self)
        if not self._alive():
            return
        if self._on_error is not None:
            self._on_error(exc)
        else:
            log.warning("Tâche en échec : %s", exc)


class _Task(QRunnable):
    def __init__(self, fn: Callable[[], Any], relay: _Relay) -> None:
        super().__init__()
        self._fn = fn
        self._relay = relay
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            result = self._fn()
        except Exception as e:
            self._relay.failed.emit(e)
            return
        self._relay.done.emit(result)


def run(
    fn: Callable[[], Any],
    on_done: Callable[[Any], None] | None = None,
    on_error: Callable[[Exception], None] | None = None,
    *,
    owner: QObject | None = None,
    pool: QThreadPool | None = None,
) -> None:
    """Run `fn()` in a worker thread; call `on_done(result)` / `on_error(exc)` in the UI
    thread. Must be called from the UI thread."""
    relay = _Relay(owner, on_done, on_error)
    _pending.add(relay)
    (pool or api_pool()).start(_Task(fn, relay))


def pending_count() -> int:
    return len(_pending)


def shutdown(timeout_ms: int = 3000) -> None:
    """Drop queued tasks and wait for running ones (call before the app exits)."""
    pools = [api_pool()] + ([_image_pool] if _image_pool is not None else [])
    for pool in pools:
        pool.clear()
    for pool in pools:
        pool.waitForDone(timeout_ms)
