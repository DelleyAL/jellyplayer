"""Display helpers for items and streams (pure functions, no Qt: unit-testable)."""

from __future__ import annotations

from typing import Any

from jellyplayer.api import ticks_to_seconds

Item = dict[str, Any]
Stream = dict[str, Any]

PLAYABLE_TYPES = {"Movie", "Episode", "Video", "MusicVideo"}
CONTAINER_TYPES = {"Folder", "CollectionFolder", "BoxSet", "UserView", "Playlist"}

LANGUAGES = {
    "fre": "Français", "fra": "Français", "fr": "Français",
    "eng": "Anglais", "en": "Anglais",
    "ger": "Allemand", "deu": "Allemand", "de": "Allemand",
    "ita": "Italien", "it": "Italien",
    "spa": "Espagnol", "es": "Espagnol",
    "jpn": "Japonais", "ja": "Japonais",
    "kor": "Coréen", "ko": "Coréen",
    "por": "Portugais", "pt": "Portugais",
    "chi": "Chinois", "zho": "Chinois", "zh": "Chinois",
    "rus": "Russe", "ru": "Russe",
    "dut": "Néerlandais", "nld": "Néerlandais", "nl": "Néerlandais",
}


def fmt_time(seconds: float) -> str:
    """1:02:05 (hours always shown)."""
    s = int(seconds)
    return f"{s // 3600:d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def fmt_runtime(ticks: int | None) -> str:
    """'1 h 52 min', '47 min', '' when unknown."""
    minutes = round(ticks_to_seconds(ticks) / 60)
    if minutes <= 0:
        return ""
    h, m = divmod(minutes, 60)
    if h and m:
        return f"{h} h {m:02d} min"
    return f"{h} h" if h else f"{m} min"


def episode_code(item: Item) -> str:
    """'S01E03' (or 'E03' / '' when numbers are missing)."""
    season, ep = item.get("ParentIndexNumber"), item.get("IndexNumber")
    if season is None and ep is None:
        return ""
    if season is None:
        return f"E{ep:02d}"
    return f"S{season:02d}E{ep or 0:02d}"


def series_years(item: Item) -> str:
    start = item.get("ProductionYear")
    if not start:
        return ""
    end = (item.get("EndDate") or "")[:4]
    if item.get("Status") == "Continuing":
        return f"Depuis {start}"
    if end and end != str(start):
        return f"{start}–{end}"
    return str(start)


def card_title(item: Item, context: str = "default") -> str:
    if item.get("Type") == "Episode":
        if context == "season":
            num = item.get("IndexNumber")
            return f"{num}. {item.get('Name', '')}" if num is not None else item.get("Name", "")
        return item.get("SeriesName") or item.get("Name", "")
    return item.get("Name", "")


def card_subtitle(item: Item, context: str = "default") -> str:
    kind = item.get("Type")
    if kind == "Episode":
        if context == "season":
            return fmt_runtime(item.get("RunTimeTicks"))
        code = episode_code(item)
        return f"{code} · {item.get('Name', '')}" if code else item.get("Name", "")
    if kind == "Series":
        return series_years(item)
    if kind == "Season":
        return item.get("SeriesName", "")
    year = item.get("ProductionYear")
    return str(year) if year else ""


def progress(item: Item) -> float:
    """Watched fraction in [0, 1) for a partially watched item, 0 otherwise."""
    ud = item.get("UserData") or {}
    if ud.get("Played"):
        return 0.0
    pct = ud.get("PlayedPercentage")
    if pct:
        return max(0.0, min(float(pct) / 100, 0.999))
    pos, total = ud.get("PlaybackPositionTicks") or 0, item.get("RunTimeTicks") or 0
    if pos > 0 and total > 0:
        return max(0.0, min(pos / total, 0.999))
    return 0.0


def is_played(item: Item) -> bool:
    return bool((item.get("UserData") or {}).get("Played"))


def unplayed_count(item: Item) -> int:
    return int((item.get("UserData") or {}).get("UnplayedItemCount") or 0)


def resume_seconds(item: Item) -> float:
    return ticks_to_seconds((item.get("UserData") or {}).get("PlaybackPositionTicks"))


def remaining_label(item: Item) -> str:
    """'Reste 1 h 12 min' for a partially watched item."""
    pos = (item.get("UserData") or {}).get("PlaybackPositionTicks") or 0
    total = item.get("RunTimeTicks") or 0
    if pos <= 0 or total <= pos:
        return ""
    left = fmt_runtime(total - pos)
    return f"Reste {left}" if left else ""


def meta_line(item: Item) -> str:
    """'2021 · 2 h 35 min · ★ 7.9 · 13+' for the details page."""
    parts: list[str] = []
    if item.get("Type") == "Series":
        years = series_years(item)
        if years:
            parts.append(years)
    elif item.get("ProductionYear"):
        parts.append(str(item["ProductionYear"]))
    runtime = fmt_runtime(item.get("RunTimeTicks"))
    if runtime and item.get("Type") != "Series":
        parts.append(runtime)
    rating = item.get("CommunityRating")
    if rating:
        parts.append(f"★ {float(rating):.1f}")
    if item.get("OfficialRating"):
        parts.append(str(item["OfficialRating"]))
    return " · ".join(parts)


def genres_line(item: Item, limit: int = 4) -> str:
    return ", ".join((item.get("Genres") or [])[:limit])


def language_name(code: str | None) -> str:
    if not code:
        return ""
    return LANGUAGES.get(code.lower(), code)


def stream_label(stream: Stream) -> str:
    """Readable label: Jellyfin's DisplayTitle (already localized by the server) or a
    composition of language, codec and flags."""
    label = stream.get("DisplayTitle") or ""
    if not label:
        bits = [language_name(stream.get("Language")) or "Inconnu"]
        if stream.get("Title"):
            bits.append(str(stream["Title"]))
        codec = (stream.get("Codec") or "").upper()
        if codec:
            bits.append(codec)
        label = " — ".join(bits)
    flags = []
    if stream.get("IsForced") and "forc" not in label.lower():
        flags.append("forcé")
    if stream.get("IsExternal") and "extern" not in label.lower():
        flags.append("externe")
    return f"{label} ({', '.join(flags)})" if flags else label


def _streams(source: dict[str, Any], kind: str) -> list[Stream]:
    return [s for s in source.get("MediaStreams") or [] if s.get("Type") == kind]


def audio_options(source: dict[str, Any]) -> list[tuple[str, int]]:
    return [(stream_label(s), int(s["Index"])) for s in _streams(source, "Audio")]


def subtitle_options(source: dict[str, Any]) -> list[tuple[str, int | None]]:
    """'Aucun' (None) first, then every subtitle stream."""
    opts: list[tuple[str, int | None]] = [("Aucun", None)]
    opts += [(stream_label(s), int(s["Index"])) for s in _streams(source, "Subtitle")]
    return opts


def default_audio_index(source: dict[str, Any]) -> int | None:
    """Server's choice (DefaultAudioStreamIndex, which follows the user's settings), else
    the default-flagged stream, else the first one."""
    audio = _streams(source, "Audio")
    indexes = {int(s["Index"]) for s in audio}
    default = source.get("DefaultAudioStreamIndex")
    if default is not None and int(default) in indexes:
        return int(default)
    for s in audio:
        if s.get("IsDefault"):
            return int(s["Index"])
    return int(audio[0]["Index"]) if audio else None


def default_subtitle_index(source: dict[str, Any]) -> int | None:
    """Server's choice (DefaultSubtitleStreamIndex; -1 or missing means none)."""
    default = source.get("DefaultSubtitleStreamIndex")
    if default is None or int(default) < 0:
        return None
    indexes = {int(s["Index"]) for s in _streams(source, "Subtitle")}
    return int(default) if int(default) in indexes else None


def source_label(source: dict[str, Any]) -> str:
    name = source.get("Name") or source.get("Container") or "Version"
    size = source.get("Size") or 0
    return f"{name} ({size / 1024**3:.1f} Gio)" if size else str(name)


def playback_title(item: Item) -> str:
    """Title of the mpv window."""
    if item.get("Type") == "Episode":
        code = episode_code(item)
        parts = [item.get("SeriesName") or "", code, item.get("Name") or ""]
        return " — ".join(p for p in parts if p)
    return item.get("Name") or ""
