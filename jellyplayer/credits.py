"""Where the end credits start, to offer the next episode before the very end.

Sources, best first:
1. an « Outro » media segment (`/MediaSegments`, filled by a server plugin such as
   Intro Skipper);
2. a chapter whose name says credits (« Credits », « Ending », « Générique », « ED »…),
   only in the last part of the episode: a « Credits » chapter in the middle is
   followed by more story (epilogue, post-credits scene).

No marker: None, and the next episode is offered when the file ends.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from jellyplayer.api import ticks_to_seconds

# A credits chapter must start in the last part of the episode.
MIN_FRACTION = 0.8
# Ignore a marker in the last seconds: the end of the file comes just after anyway.
MIN_REMAINING = 5.0

_CREDITS = re.compile(
    r"\b(credits?|end ?credits|credits ?start|ending|outro|ed|generique( de fin)?|fin)\b"
)


def _normalize(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return plain.lower().strip()


def is_credits_name(name: str | None) -> bool:
    return bool(name) and bool(_CREDITS.search(_normalize(name or "")))


def credits_start(
    duration: float | None,
    *,
    chapters: list[dict[str, Any]] | None = None,
    segments: list[dict[str, Any]] | None = None,
) -> float | None:
    """Seconds at which the credits start, or None if nothing says so."""
    if not duration or duration <= 0:
        return None

    def usable(t: float) -> bool:
        return 0 < t < duration - MIN_REMAINING

    outros = sorted(
        ticks_to_seconds(s.get("StartTicks"))
        for s in segments or []
        if s.get("Type") == "Outro"
    )
    for t in outros:
        if usable(t):
            return t

    for ch in sorted(chapters or [], key=lambda c: c.get("StartPositionTicks") or 0):
        t = ticks_to_seconds(ch.get("StartPositionTicks"))
        if t >= duration * MIN_FRACTION and usable(t) and is_credits_name(ch.get("Name")):
            return t
    return None
