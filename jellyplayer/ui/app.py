"""Entry point of the graphical app: `python -m jellyplayer`."""

from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication

from jellyplayer import config
from jellyplayer.ui import theme, workers
from jellyplayer.ui.main_window import MainWindow


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s : %(message)s")
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(config.APP_NAME)
    app.setApplicationDisplayName(config.APP_NAME)
    theme.apply(app)
    window = MainWindow(config.load())
    window.show()
    code = app.exec()
    workers.shutdown()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
