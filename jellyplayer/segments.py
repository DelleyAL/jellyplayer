"""Parts of an episode the player reacts to: intro and recap (skip button), end credits
(next episode offered before the very end).

Intro and recap come only from media segments (`/MediaSegments`, filled by a server
plugin such as Intro Skipper). End credits, best source first:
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
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from jellyplayer.api import ticks_to_seconds

# A credits chapter must start in the last part of the episode.
MIN_FRACTION = 0.8
# Ignore a marker in the last seconds: the end of the file comes just after anyway.
MIN_REMAINING = 5.0

_CREDITS = re.compile(
    r"\b(credits?|end ?credits|credits ?start|ending|outro|ed|generique( de fin)?|fin)\b"
)


# Shorter segments are not worth a button (detection noise).
MIN_SKIP = 5.0
# An intro starting this early is « at the very beginning »: skipped by itself when the
# episode follows another one (same value in web/js/labels.js).
INTRO_AT_START = 30.0


class ZoneKind(StrEnum):
    INTRO = "intro"
    RECAP = "recap"
    CREDITS = "credits"


@dataclass(frozen=True)
class Zone:
    kind: ZoneKind
    start: float  # seconds
    end: float


def zone_at(zones: list[Zone], position: float) -> Zone | None:
    """The zone playing at `position` (first one if they overlap)."""
    for z in zones:
        if z.start <= position < z.end:
            return z
    return None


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


def skip_zones(segments: list[dict[str, Any]] | None) -> list[Zone]:
    """Intro and recap zones from media segments, in time order."""
    kinds = {"Intro": ZoneKind.INTRO, "Recap": ZoneKind.RECAP}
    zones = []
    for seg in segments or []:
        kind = kinds.get(seg.get("Type") or "")
        if kind is None:
            continue
        start = ticks_to_seconds(seg.get("StartTicks"))
        end = ticks_to_seconds(seg.get("EndTicks"))
        if end - start >= MIN_SKIP:
            zones.append(Zone(kind, start, end))
    return sorted(zones, key=lambda z: z.start)


def episode_zones(
    duration: float | None,
    *,
    chapters: list[dict[str, Any]] | None = None,
    segments: list[dict[str, Any]] | None = None,
) -> list[Zone]:
    """Every zone of an episode: intro / recap, then the end credits up to the end."""
    zones = skip_zones(segments)
    start = credits_start(duration, chapters=chapters, segments=segments)
    if start is not None and duration:
        zones.append(Zone(ZoneKind.CREDITS, start, duration + 1.0))  # through the end
    return zones
