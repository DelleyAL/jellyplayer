"""Entry point for `python -m jellyplayer`: the graphical app.

The command-line test tool stays available as `python -m jellyplayer.cli`.
"""

from jellyplayer.ui.app import main

if __name__ == "__main__":
    raise SystemExit(main())
