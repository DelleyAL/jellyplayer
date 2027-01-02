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
    """mpv track id (value for aid/sid) of the Jellyfin stream `index`, None if not found.

    An embedded subtitle may also be loaded as a local copy (external track, see
    `ui.playback.SubtitlePrefetch`): the copy wins, selecting it needs no network.
    """
    found: int | None = None
    for t in tracks:
        if jellyfin_index(streams, tracks, t, external) == index:
            if t.get("external"):
                return int(t["id"])
            if found is None:
                found = int(t["id"])
    return found


# -- automatic choice (preference VF / VO) --------------------------------------------

FRENCH = {"fre", "fra", "fr", "french", "français", "francais"}
ENGLISH = {"eng", "en", "english"}
# Next to an English track, these are almost always the original (anime, K-dramas…):
# releases rarely dub into them.
ASIAN_ORIGINALS = {"jpn", "ja", "kor", "ko", "zho", "chi", "zh", "cmn", "yue"}


def _lang(s: Stream) -> str:
    return (s.get("Language") or "").strip().lower()


def _by_type(streams: list[Stream], jf_type: str) -> list[Stream]:
    return sorted(
        (s for s in streams if s.get("Type") == jf_type), key=lambda s: int(s.get("Index", 0))
    )


def _first(candidates: list[Stream]) -> Stream | None:
    """Default-flagged candidate first, else the first one."""
    for s in candidates:
        if s.get("IsDefault"):
            return s
    return candidates[0] if candidates else None


def _is_commentary(s: Stream) -> bool:
    return "comment" in (s.get("Title") or "").lower()


def choose_audio(streams: list[Stream], pref: str) -> int | None:
    """Jellyfin Index of the audio stream to play.

    VF: French, else English, else the original / default / first track.
    VO: the track flagged original (Matroska FlagOriginal, `IsOriginal`), else Japanese /
    Korean / Chinese (anime and Asian films: the English track is the dub), else English
    (rather than a Russian or other dub listed first), else the first non-French track
    (a French track next to another language is usually the dub), else the default /
    first one. Commentary tracks only as a last resort.
    """
    audio = _by_type(streams, "Audio")
    if not audio:
        return None
    original = [s for s in audio if s.get("IsOriginal")]
    main = [s for s in audio if not _is_commentary(s)]
    if pref == "vf":
        order = [
            [s for s in main if _lang(s) in FRENCH],
            [s for s in main if _lang(s) in ENGLISH],
            original,
        ]
    else:
        order = [
            original,
            [s for s in main if _lang(s) in ASIAN_ORIGINALS],
            [s for s in main if _lang(s) in ENGLISH],
            [s for s in main if _lang(s) not in FRENCH],
        ]
    for candidates in [*order, main, audio]:
        chosen = _first(candidates)
        if chosen is not None:
            return int(chosen["Index"])
    return None


def same_language_audio(streams: list[Stream], like: Stream | None) -> int | None:
    """Jellyfin Index of the audio in the language of `like`, a track chosen in another
    episode: the one with the same title (« VFQ ») if there is one, never another commentary.
    None when this file does not have that language."""
    lang = _lang(like or {})
    if like is None or not lang:
        return None
    known = next((names for names in (FRENCH, ENGLISH) if lang in names), {lang})
    same = [s for s in _by_type(streams, "Audio") if _lang(s) in known]
    title = [s for s in same if (s.get("Title") or "") == (like.get("Title") or "")]
    chosen = _first(title) or _first([s for s in same if not _is_commentary(s)])
    return int(chosen["Index"]) if chosen is not None else None


# In the title of a track that only has the foreign-language parts or the signs.
FORCED_WORDS = ("forced", "forcé", "force", "signs", "songs", "panneaux", "edits")
IMAGE_CODECS = {"pgssub", "hdmv_pgs_subtitle", "pgs", "dvdsub", "dvd_subtitle", "vobsub"}


def is_forced(s: Stream) -> bool:
    title = (s.get("Title") or "").lower()
    return bool(s.get("IsForced")) or any(w in title for w in FORCED_WORDS)


def best_subtitle(subtitles: list[Stream]) -> Stream | None:
    """The one to offer among the subtitles of one language: a full track before a forced one,
    text before image, hearing-impaired then commentary last."""

    def rank(s: Stream) -> tuple[bool, bool, bool, bool, bool, int]:
        return (
            _is_commentary(s),
            is_forced(s),
            (s.get("Codec") or "").lower() in IMAGE_CODECS,
            bool(s.get("IsHearingImpaired")),
            not s.get("IsDefault"),
            int(s.get("Index", 0)),
        )

    return min(subtitles, key=rank) if subtitles else None


def _french_subtitles(streams: list[Stream]) -> list[Stream]:
    return [s for s in _by_type(streams, "Subtitle")
            if _lang(s) in FRENCH and not _is_commentary(s)]  # fmt: skip


def _french_audio(streams: list[Stream], audio_index: int | None) -> bool:
    audio = next((s for s in streams if s.get("Index") == audio_index), None)
    return audio is None or _lang(audio) in FRENCH


def _index(s: Stream | None) -> int | None:
    return int(s["Index"]) if s is not None else None


def off_subtitle(streams: list[Stream]) -> int | None:
    """Jellyfin Index of what « Aucun » shows, whatever the audio: the French forced subtitles,
    that is only the parts in another language than the film's, in the language of the app."""
    return _index(best_subtitle([s for s in _french_subtitles(streams) if is_forced(s)]))


def choose_subtitle(streams: list[Stream], audio_index: int | None) -> int | None:
    """Jellyfin Index of the automatic subtitles with `audio_index`, None for none.

    French audio: as « Aucun », only the parts in another language. Other audio: full French
    subtitles, else the forced ones. Never the subtitles of a commentary.
    """
    if _french_audio(streams, audio_index):
        return off_subtitle(streams)
    return _index(best_subtitle(_french_subtitles(streams)))


def same_subtitle(streams: list[Stream], like: Stream) -> int | None:
    """Jellyfin Index of the subtitles in the language of `like`, chosen in another episode.
    None when this file has none."""
    known = next((names for names in (FRENCH, ENGLISH) if _lang(like) in names), {_lang(like)})
    return _index(best_subtitle([s for s in _by_type(streams, "Subtitle") if _lang(s) in known]))


# What is kept of a track chosen by hand, to find the same one in another episode.
MEMO = ("Language", "Title", "IsForced", "IsHearingImpaired")


def memo(streams: list[Stream], index: int | None) -> Stream | None:
    """The track `index` as it is kept for the series; None for no subtitles."""
    stream = next((s for s in streams if s.get("Index") == index), None)
    return {k: stream[k] for k in MEMO if stream.get(k)} if stream is not None else None


def subtitle_memo(streams: list[Stream], index: int | None) -> Stream | None:
    """The same for subtitles: None also for what « Aucun » shows."""
    return None if index == off_subtitle(streams) else memo(streams, index)


def subtitle_for(
    streams: list[Stream],
    audio_index: int | None,
    subtitles: str = "auto",
    kept: Mapping[str, Stream | None] | None = None,
) -> int | None:
    """Jellyfin Index of the subtitles to show with `audio_index`; see `choose_streams`."""
    off = off_subtitle(streams)
    if kept and "subtitle" in kept:
        like = kept["subtitle"]
        # Forced French: how « Aucun » was kept by older versions.
        if like is None or (off is not None and is_forced(like) and _lang(like) in FRENCH):
            return off
        if (same := same_subtitle(streams, like)) is not None:
            return same
    return off if subtitles == "none" else choose_subtitle(streams, audio_index)


def choose_streams(
    streams: list[Stream],
    pref: str,
    subtitles: str = "auto",
    kept: Mapping[str, Stream | None] | None = None,
) -> tuple[int | None, int | None]:
    """(audio, subtitle) Jellyfin indexes for the language preference "vf" or "vo".

    `subtitles="none"`: « Aucun » by default, which still shows the parts in another language
    (`off_subtitle`). `kept`: tracks chosen by hand for this series, see `memo`
    ({"audio": …, "subtitle": …}, either may be missing). They come before the preference;
    `"subtitle": None` means « Aucun ».
    """
    audio = same_language_audio(streams, (kept or {}).get("audio"))
    if audio is None:
        audio = choose_audio(streams, pref)
    return audio, subtitle_for(streams, audio, subtitles, kept)
