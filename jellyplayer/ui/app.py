"""Entry point of the graphical app: `python -m jellyplayer` or JellyPlayer.exe."""

from __future__ import annotations

import logging
import os
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from jellyplayer import config, paths, update
from jellyplayer.ui import theme, workers
from jellyplayer.ui.main_window import MainWindow

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s : %(message)s"


def setup_logging() -> None:
    """Log to %LOCALAPPDATA%\\JellyPlayer\\logs (the .exe has no console), and to the
    console when there is one. The token is never logged."""
    handlers: list[logging.Handler] = []
    try:
        log_dir = paths.log_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
        handlers.append(
            RotatingFileHandler(
                log_dir / "jellyplayer.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
            )
        )
    except OSError:
        pass
    if sys.stderr is not None:  # None in the windowed .exe
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT, handlers=handlers, force=True)
    # Only warnings from the HTTP libraries (their INFO lines list every request).
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


def prepare_platform() -> None:
    """Before QApplication. Linux (Raspberry Pi OS uses Wayland): mpv needs an X11 window
    id to draw into, so Qt runs through XWayland unless told otherwise."""
    if (
        paths.IS_LINUX
        and os.environ.get("WAYLAND_DISPLAY")
        and not os.environ.get("QT_QPA_PLATFORM")
        and not paths.use_render_api()
    ):
        os.environ["QT_QPA_PLATFORM"] = "xcb"


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv
    setup_logging()
    if update.supported():
        if len(argv) == 3 and argv[1] == update.INSTALL_FLAG:
            return update.run_installer(Path(argv[2]))
        threading.Thread(target=update.clean, daemon=True).start()
    prepare_platform()
    app = QApplication(argv)
    app.setApplicationName(config.APP_NAME)
    app.setApplicationDisplayName(config.APP_NAME)
    if paths.icon_path().exists():
        app.setWindowIcon(QIcon(str(paths.icon_path())))
    cfg = config.load()
    theme.apply(app, str(cfg.prefs.get("theme", "system")))
    window = MainWindow(cfg)
    window.show()
    code = app.exec()
    workers.shutdown()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
