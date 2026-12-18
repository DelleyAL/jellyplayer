"""Entry point for `python -m jellyplayer` (phase 1: delegates to the CLI)."""

from jellyplayer.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
