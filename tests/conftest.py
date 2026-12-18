import os
import time
from collections.abc import Callable

import pytest

# Qt without a display (CI, remote sessions): must be set before QApplication exists.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    from jellyplayer.ui import theme

    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    yield app
    from jellyplayer.ui import workers

    workers.shutdown()


@pytest.fixture
def wait_until(qapp) -> Callable[..., None]:
    """Process Qt events until `cond()` is true (fails after `timeout` seconds)."""

    def wait(cond: Callable[[], bool], timeout: float = 5.0) -> None:
        deadline = time.monotonic() + timeout
        while not cond():
            if time.monotonic() > deadline:
                raise AssertionError("condition jamais remplie")
            qapp.processEvents()
            time.sleep(0.005)

    return wait
