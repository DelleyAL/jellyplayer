"""Mapping between mpv tracks and Jellyfin MediaStreams.

mpv `aid`/`sid` are numbered per type; `ff-index` is the ffprobe stream index inside
the file. Jellyfin's `Index` is global and puts external subtitles FIRST, so embedded
streams are shifted by the number of external streams:

    Jellyfin: #0 Subtitle (external)  #1 Video  #2 Audio  #3 Subtitle
    mpv:                              ff 0      ff 1      ff 2

Rule: Jellyfin Index = ff-index + number of external streams, checked against the
stream type. If the check fails (unexpected layout), fall back to matching the n-th
embedded mpv track of a type with the n-th embedded Jellyfin stream of that type.

External subtitles are loaded in mpv with `sub-add <url>`: mpv reports them with
`external: true` and `external-filename: <url>`, and `external` (url -> Jellyfin Index)
maps them back.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

MPV_TO_JELLYFIN_TYPE = {"video": "Video", "audio": "Audio", "sub": "Subtitle"}

Stream = dict[str, Any]
Track = dict[str, Any]


def _is_embedded_track(t: Track) -> bool:
    return not t.get("external") and t.get("ff-index") is not None


def _embedded_streams(streams: list[Stream], jf_type: str) -> list[Stream]:
    return sorted(
        (s for s in streams if s.get("Type") == jf_type and not s.get("IsExternal")),
        key=lambda s: s.get("Index", 0),
    )


def _embedded_tracks(tracks: list[Track], kind: str) -> list[Track]:
    return sorted(
        (t for t in tracks if t.get("type") == kind and _is_embedded_track(t)),
        key=lambda t: int(t["ff-index"]),
    )


def external_count(streams: list[Stream]) -> int:
    return sum(1 for s in streams if s.get("IsExternal"))


def jellyfin_index(
    streams: list[Stream],
    tracks: list[Track],
    track: Track,
    external: Mapping[str, int] | None = None,
) -> int | None:
    """Jellyfin `Index` of mpv `track` (one of `tracks`), None if unmappable."""
    kind = track.get("type") or ""
    jf_type = MPV_TO_JELLYFIN_TYPE.get(kind)
    if jf_type is None:
        return None
    if track.get("external"):
        return (external or {}).get(track.get("external-filename") or "")
    if not _is_embedded_track(track):
        return None

    target = int(track["ff-index"]) + external_count(streams)
    for s in streams:
        if s.get("Index") == target:
            if s.get("Type") == jf_type and not s.get("IsExternal"):
                return target
            break

    same_type = _embedded_tracks(tracks, kind)
    rank = next((i for i, t in enumerate(same_type) if t.get("id") == track.get("id")), None)
    jf_same = _embedded_streams(streams, jf_type)
    if rank is not None and rank < len(jf_same):
        return int(jf_same[rank]["Index"])
    return None


def selected_jellyfin_index(
    streams: list[Stream],
    tracks: list[Track],
    kind: str,
    external: Mapping[str, int] | None = None,
) -> int | None:
    """Jellyfin Index of the selected mpv track of `kind` ("audio" / "sub"), None if none."""
    for t in tracks:
        if t.get("type") == kind and t.get("selected"):
            return jellyfin_index(streams, tracks, t, external)
    return None


def mpv_track_id(
    streams: list[Stream],
    tracks: list[Track],
    index: int,
    external: Mapping[str, int] | None = None,
) -> int | None:
    """mpv track id (value for aid/sid) of the Jellyfin stream `index`, None if not found."""
    for t in tracks:
        if jellyfin_index(streams, tracks, t, external) == index:
            return int(t["id"])
    return None
