"""Display helpers for items and streams (pure functions, no Qt: unit-testable)."""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from jellyplayer.api import ticks_to_seconds

Item = dict[str, Any]
Stream = dict[str, Any]

PLAYABLE_TYPES = {"Movie", "Episode", "Video", "MusicVideo"}
CONTAINER_TYPES = {"Folder", "CollectionFolder", "BoxSet", "UserView", "Playlist"}
# Entries of an item's People (cast and crew): shown as round cards.
PERSON_TYPES = {"Actor", "GuestStar", "Director", "Writer", "Producer", "Composer", "Person"}

# ISO 639 codes (639-2/B, 639-2/T and 639-1) -> French name.
_LANGS: list[tuple[str, tuple[str, ...]]] = [
    ("Français", ("fre", "fra", "fr")),
    ("Anglais", ("eng", "en")),
    ("Allemand", ("ger", "deu", "de")),
    ("Italien", ("ita", "it")),
    ("Espagnol", ("spa", "es")),
    ("Portugais", ("por", "pt")),
    ("Néerlandais", ("dut", "nld", "nl")),
    ("Japonais", ("jpn", "ja")),
    ("Coréen", ("kor", "ko")),
    ("Chinois", ("chi", "zho", "zh")),
    ("Cantonais", ("yue",)),
    ("Russe", ("rus", "ru")),
    ("Ukrainien", ("ukr", "uk")),
    ("Polonais", ("pol", "pl")),
    ("Tchèque", ("cze", "ces", "cs")),
    ("Slovaque", ("slo", "slk", "sk")),
    ("Hongrois", ("hun", "hu")),
    ("Roumain", ("rum", "ron", "ro")),
    ("Bulgare", ("bul", "bg")),
    ("Grec", ("gre", "ell", "el")),
    ("Turc", ("tur", "tr")),
    ("Arabe", ("ara", "ar")),
    ("Hébreu", ("heb", "he")),
    ("Persan", ("per", "fas", "fa")),
    ("Hindi", ("hin", "hi")),
    ("Tamoul", ("tam", "ta")),
    ("Télougou", ("tel", "te")),
    ("Thaï", ("tha", "th")),
    ("Vietnamien", ("vie", "vi")),
    ("Indonésien", ("ind", "id")),
    ("Malais", ("may", "msa", "ms")),
    ("Filipino", ("fil", "tgl", "tl")),
    ("Danois", ("dan", "da")),
    ("Suédois", ("swe", "sv")),
    ("Norvégien", ("nor", "nob", "nno", "no", "nb", "nn")),
    ("Finnois", ("fin", "fi")),
    ("Islandais", ("ice", "isl", "is")),
    ("Estonien", ("est", "et")),
    ("Letton", ("lav", "lv")),
    ("Lituanien", ("lit", "lt")),
    ("Croate", ("hrv", "hr")),
    ("Serbe", ("srp", "sr")),
    ("Slovène", ("slv", "sl")),
    ("Bosniaque", ("bos", "bs")),
    ("Macédonien", ("mac", "mkd", "mk")),
    ("Albanais", ("alb", "sqi", "sq")),
    ("Catalan", ("cat", "ca")),
    ("Basque", ("baq", "eus", "eu")),
    ("Galicien", ("glg", "gl")),
    ("Latin", ("lat", "la")),
]
LANGUAGES = {code: name for name, codes in _LANGS for code in codes}
UNKNOWN_LANGS = {"", "und", "unk", "mis", "mul", "zxx", "none"}


def half_up(value: float) -> int:
    """Nearest integer, halves up as in the web app (Python's round() goes to the even one)."""
    return math.floor(value + 0.5)


def fmt_rating(rating: Any) -> str:
    """'7.3' for 7.25, as in the web app."""
    return str(Decimal(float(rating)).quantize(Decimal("0.1"), ROUND_HALF_UP))


def fmt_time(seconds: float) -> str:
    """1:02:05 (hours always shown)."""
    s = int(seconds)
    return f"{s // 3600:d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def fmt_runtime(ticks: int | None) -> str:
    """'1 h 52 min', '47 min', '' when unknown."""
    minutes = half_up(ticks_to_seconds(ticks) / 60)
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
    if item.get("Type") in PERSON_TYPES:
        return item.get("Name") or ""
    if item.get("Type") == "Episode":
        if context == "season":
            num = item.get("IndexNumber")
            name = item.get("Name") or ""
            return f"{num}. {name}" if num is not None else name
        return item.get("SeriesName") or item.get("Name") or ""
    return item.get("Name") or ""


def card_subtitle(item: Item, context: str = "default") -> str:
    kind = item.get("Type")
    if kind in PERSON_TYPES:
        return item.get("Role") or ""
    if kind == "Request":
        return item.get("Subtitle") or ""
    if kind == "Episode":
        if context == "season":
            return fmt_runtime(item.get("RunTimeTicks"))
        code = episode_code(item)
        return f"{code} · {item.get('Name') or ''}" if code else (item.get("Name") or "")
    if kind == "Series":
        return series_years(item)
    if kind == "Season":
        return item.get("SeriesName") or ""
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


def position_fraction(item: Item) -> float:
    """Like `progress`, also for a title already seen once and started again."""
    pos, total = resume_seconds(item), ticks_to_seconds(item.get("RunTimeTicks"))
    return min(pos / total, 0.999) if pos > 0 and total > 0 else 0.0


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


def is_favorite(item: Item) -> bool:
    return bool((item.get("UserData") or {}).get("IsFavorite"))


def fmt_clock(seconds: float) -> str:
    """05:27, or 1:02:05 from one hour."""
    s = int(max(0.0, seconds))
    if s >= 3600:
        return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"
    return f"{s // 60:02d}:{s % 60:02d}"


def clock_label(item: Item) -> str:
    """'05:27 / 23:49' for a partially watched item."""
    pos, total = resume_seconds(item), ticks_to_seconds(item.get("RunTimeTicks"))
    return f"{fmt_clock(pos)} / {fmt_clock(total)}" if pos > 0 and total > 0 else ""


def rating_badge(item: Item) -> str:
    rating = item.get("CommunityRating")
    return fmt_rating(rating) if rating else ""


def ends_at(item: Item, from_seconds: float = 0.0, now: datetime | None = None) -> str:
    """'Fin à 23:41' when played now from `from_seconds`."""
    left = ticks_to_seconds(item.get("RunTimeTicks")) - from_seconds
    if not item.get("RunTimeTicks") or left <= 0:
        return ""
    return f"Fin à {(now or datetime.now()) + timedelta(seconds=left):%H:%M}"


def tech_chips(source: dict[str, Any] | None) -> list[str]:
    """What the file holds, in a few words: 4K, HDR, HEVC, Atmos, 5.1…"""
    streams = (source or {}).get("MediaStreams") or []
    out: list[str] = []
    video = next((s for s in streams if s.get("Type") == "Video"), None)
    if video:
        w, h = video.get("Width") or 0, video.get("Height") or 0
        if w >= 3200 or h >= 2000:
            out.append("4K")
        elif w >= 1800 or h >= 1000:
            out.append("1080p")
        elif w >= 1200 or h >= 700:
            out.append("720p")
        dynamic = str(video.get("VideoRangeType") or video.get("VideoRange") or "").upper()
        if dynamic.startswith("DOVI"):
            out.append("Dolby Vision")
        elif "HDR10PLUS" in dynamic:
            out.append("HDR10+")
        elif "HDR" in dynamic or "HLG" in dynamic:
            out.append("HDR")
        codecs = {"hevc": "HEVC", "h264": "H.264", "av1": "AV1", "vp9": "VP9"}
        codec = codecs.get((video.get("Codec") or "").lower())
        if codec:
            out.append(codec + (" 10 bits" if video.get("BitDepth") == 10 else ""))
    audio = [s for s in streams if s.get("Type") == "Audio"]
    if any(re.search("atmos", f"{s.get('Profile')} {s.get('DisplayTitle')}", re.I) for s in audio):
        out.append("Atmos")
    channels = max((s.get("Channels") or 0 for s in audio), default=0)
    if channels >= 6:
        out.append("7.1" if channels >= 8 else "5.1")
    return out


_B83 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz#$%*+,-.:;=?@[]^_{|}~"
Rgb = tuple[int, int, int]


def blurhash_color(blurhash: str | None) -> Rgb | None:
    """Average colour of a picture, stored in characters 2 to 6 of its BlurHash."""
    if not blurhash or len(blurhash) < 6 or any(c not in _B83 for c in blurhash[2:6]):
        return None
    v = 0
    for c in blurhash[2:6]:
        v = v * 83 + _B83.index(c)
    return (v >> 16) & 255, (v >> 8) & 255, v & 255


def tint_color(rgb: Rgb) -> Rgb:
    """Page background from a picture's colour: same hue, softened, always dark enough
    for white text."""
    grey = sum(rgb) / 3
    soft = [grey + (c - grey) * 0.55 for c in rgb]
    peak = max(*soft, 1.0)
    target = min(64.0, max(44.0, peak * 0.5))
    r, g, b = (half_up(c * target / peak) for c in soft)
    return r, g, b


def item_tint(item: Item) -> Rgb | None:
    hashes = item.get("ImageBlurHashes") or {}
    for kind in ("Backdrop", "Primary", "Thumb"):
        rgb = blurhash_color(next(iter((hashes.get(kind) or {}).values()), None))
        if rgb is not None:
            return tint_color(rgb)
    return None


# Rows of the home page, in their default order (same ids as the web app).
HOME_ROWS: list[tuple[str, str]] = [
    ("resume", "Reprendre la lecture"),
    ("nextup", "À suivre"),
    ("media", "Mes médias"),
    ("favorites", "Ma liste"),
    ("requests", "Demandes récentes"),
    ("latest", "Ajouts récents (films, séries)"),
    ("because", "Parce que vous avez regardé…"),
    ("genres", "Genres au hasard"),
]


def home_rows(saved: Any) -> list[tuple[str, bool]]:
    """Saved order and choices, completed with the rows added since: each one after the row
    it follows by default."""
    known = {row_id for row_id, _ in HOME_ROWS}
    rows: dict[str, bool] = {}
    for row in saved if isinstance(saved, list) else []:
        if isinstance(row, dict) and row.get("id") in known:
            rows.setdefault(row["id"], row.get("on") is not False)
    out = list(rows.items())
    before = None
    for row_id, _ in HOME_ROWS:
        if row_id not in rows:
            at = next((i + 1 for i, (r, _on) in enumerate(out) if r == before), 0)
            out.insert(at, (row_id, True))
        before = row_id
    return out


def ratings(item: Item) -> list[str]:
    """['★ 7.9', '🍅 87 %']: audience rating (TMDB / IMDb) and Rotten Tomatoes score."""
    out: list[str] = []
    rating = item.get("CommunityRating")
    if rating:
        out.append(f"★ {fmt_rating(rating)}")
    critic = item.get("CriticRating")
    if critic is not None:
        out.append(f"🍅 {half_up(float(critic))} %")
    return out


def tagline(item: Item) -> str:
    return next((t for t in item.get("Taglines") or [] if t), "")


def people_line(item: Item, kinds: tuple[str, ...], limit: int = 3) -> str:
    people = item.get("People") or []
    names = [p["Name"] for p in people if p.get("Type") in kinds and p.get("Name")]
    return ", ".join(dict.fromkeys(names[:limit]))


def cast(item: Item, limit: int = 20) -> list[Item]:
    return [p for p in item.get("People") or [] if p.get("Type") in ("Actor", "GuestStar")][:limit]


def trailers(item: Item) -> list[tuple[str, str]]:
    """(name, url) of the remote trailers, French ones first, duplicates removed."""
    seen: set[str] = set()
    out: list[tuple[str, str]] = []
    for t in item.get("RemoteTrailers") or []:
        url = t.get("Url") or ""
        if not url or url in seen:
            continue
        seen.add(url)
        out.append((t.get("Name") or "Bande-annonce", url))

    def french(entry: tuple[str, str]) -> int:
        name = entry[0].lower()
        return 0 if any(w in name for w in ("vf", "français", "french")) else 1

    return sorted(out, key=french)


def hero_meta(item: Item) -> str:
    """'★ 7.9  |  🍅 87 %  |  2021  |  Aventure  |  13+' for the home banner."""
    year = str(item.get("ProductionYear") or "")
    if item.get("Type") == "Series":
        year = series_years(item)
    runtime = "" if item.get("Type") == "Series" else fmt_runtime(item.get("RunTimeTicks"))
    parts = [*ratings(item), year, runtime, genres_line(item, 2), item.get("OfficialRating") or ""]
    return "   |   ".join(p for p in parts if p)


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
    parts += ratings(item)
    if item.get("OfficialRating"):
        parts.append(str(item["OfficialRating"]))
    return " · ".join(parts)


def genres_line(item: Item, limit: int = 4) -> str:
    return ", ".join((item.get("Genres") or [])[:limit])


def language_name(code: str | None) -> str:
    if not code or code.lower() in UNKNOWN_LANGS:
        return ""
    return LANGUAGES.get(code.lower(), code)


# -- audio and subtitle track names ----------------------------------------------------
# Jellyfin's DisplayTitle mixes English language names, codecs, the stream title (often a
# release group or a muxer's « handler ») and « Par défaut »: « Forced - Russian - Par
# défaut - SUBRIP ». The app builds its own French name instead: language, region when it
# tells two tracks apart, and a few useful mentions. The stream title is only searched for
# keywords, never shown.

# (keywords in the title, region shown) — first match wins.
_REGIONS: list[tuple[tuple[str, ...], str]] = [
    (("canad", "québ", "queb", "vfq", "fr-ca", "(ca)"), "Canada"),
    (("belg",), "Belgique"),
    (("suisse", "swiss"), "Suisse"),
    (("vff", "vf2", "france", "fr-fr", "parisian", "européen", "european french"), "France"),
    (("brazil", "brésil", "bresil", "pt-br"), "Brésil"),
    (("portugal", "european portuguese", "pt-pt"), "Portugal"),
    (("latin", "latam", "latino", "es-419", "mexic"), "Amérique latine"),
    (("castilian", "castellano", "spain", "españa", "es-es"), "Espagne"),
    (("simplified", "simplifié", "zh-hans", "chs"), "simplifié"),
    (("traditional", "traditionnel", "zh-hant", "cht"), "traditionnel"),
    (("cantonese",), "cantonais"),
    (("hong kong",), "Hong Kong"),
    (("taiwan",), "Taïwan"),
    (("united states", "american", "en-us"), "États-Unis"),
    (("united kingdom", "british", "en-gb"), "Royaume-Uni"),
]

_FORCED_WORDS = ("forced", "forcé", "force", "signs", "songs", "panneaux", "edits")
_SDH_WORDS = ("sdh", "hearing", "malentendant", "cc", "hi)", "[hi]", "(hi")
_COMMENTARY_WORDS = ("comment",)
_FULL_WORDS = ("full", "complet", "complete", "dialogue")
_IMAGE_CODECS = {"pgssub", "hdmv_pgs_subtitle", "pgs", "dvdsub", "dvd_subtitle", "vobsub"}


def _title(stream: Stream) -> str:
    return (stream.get("Title") or "").lower()


def _has(text: str, words: tuple[str, ...]) -> bool:
    for w in words:
        if w in ("cc",):  # short word: whole word only
            if w in re.sub(r"[\[\]()]", " ", text).split():
                return True
        elif w in text:
            return True
    return False


def track_region(stream: Stream) -> str:
    title = _title(stream)
    for words, region in _REGIONS:
        if _has(title, words):
            return region
    return ""


def is_forced_track(stream: Stream) -> bool:
    return bool(stream.get("IsForced")) or _has(_title(stream), _FORCED_WORDS)


def is_sdh_track(stream: Stream) -> bool:
    return bool(stream.get("IsHearingImpaired")) or _has(_title(stream), _SDH_WORDS)


def _language(stream: Stream) -> str:
    return language_name(stream.get("Language"))


def _lang_key(stream: Stream) -> str:
    return _language(stream) or "?"


def _channels(stream: Stream) -> str:
    layout = (stream.get("ChannelLayout") or "").lower()
    channels = stream.get("Channels") or 0
    if layout.startswith("7.1") or channels == 8:
        return "7.1"
    if layout.startswith("5.1") or channels == 6:
        return "5.1"
    if layout in ("stereo", "2.0") or channels == 2:
        return "Stéréo"
    if layout == "mono" or channels == 1:
        return "Mono"
    return ""


def _audio_format(stream: Stream) -> str:
    """Only the formats worth knowing (Atmos, DTS, TrueHD), not AAC / AC3 / Opus."""
    codec = (stream.get("Codec") or "").lower()
    profile = (stream.get("Profile") or "").lower()
    if "atmos" in profile:
        return "Atmos"
    if codec == "truehd":
        return "TrueHD"
    if codec == "dts":
        if "ma" in profile.split() or "hd" in profile:
            return "DTS-HD"
        return "DTS"
    return ""


def _base_label(stream: Stream, show_region: bool, show_full: bool) -> str:
    kind = stream.get("Type")
    name = _language(stream) or ("Langue inconnue" if kind == "Audio" else "Inconnu")
    region = track_region(stream) if show_region else ""
    if region:
        name = f"{name} ({region})"
    bits: list[str] = []
    if kind == "Audio":
        if _has(_title(stream), _COMMENTARY_WORDS):
            bits.append("commentaire")
        fmt = " ".join(x for x in (_channels(stream), _audio_format(stream)) if x)
        if fmt:
            bits.append(fmt)
    else:
        if _has(_title(stream), _COMMENTARY_WORDS):
            bits.append("commentaire")
        elif is_forced_track(stream):
            bits.append("forcé")
        elif show_full:
            bits.append("complet")
        if is_sdh_track(stream):
            bits.append("SDH")
        if stream.get("IsExternal"):
            bits.append("externe")
    return " — ".join([name, *bits])


def _labels(streams: list[Stream]) -> dict[int, str]:
    """French name of each stream (same type), made unique within the list."""
    regions: dict[str, set[str]] = {}
    forced_langs: set[str] = set()
    for s in streams:
        regions.setdefault(_lang_key(s), set()).add(track_region(s))
        if s.get("Type") == "Subtitle" and is_forced_track(s):
            forced_langs.add(_lang_key(s))
    labels: dict[int, str] = {}
    for s in streams:
        key = _lang_key(s)
        labels[int(s["Index"])] = _base_label(
            s, show_region=len(regions[key]) > 1, show_full=key in forced_langs
        )
    # Still the same name: say text / image for subtitles, then number them.
    by_label: dict[str, list[Stream]] = {}
    for s in streams:
        by_label.setdefault(labels[int(s["Index"])], []).append(s)
    for label, group in by_label.items():
        if len(group) < 2:
            continue
        if group[0].get("Type") == "Subtitle":
            kinds = {(s.get("Codec") or "").lower() in _IMAGE_CODECS for s in group}
            if len(kinds) > 1:
                for s in group:
                    image = (s.get("Codec") or "").lower() in _IMAGE_CODECS
                    labels[int(s["Index"])] = f"{label} — {'image' if image else 'texte'}"
                continue
        for n, s in enumerate(group, 1):
            labels[int(s["Index"])] = f"{label} ({n})"
    return labels


def _streams(source: dict[str, Any], kind: str) -> list[Stream]:
    return [s for s in source.get("MediaStreams") or [] if s.get("Type") == kind]


def _main_languages(source: dict[str, Any]) -> set[str]:
    """French, English and the languages of the audio tracks."""
    langs = {"Français", "Anglais"}
    langs |= {_language(s) for s in _streams(source, "Audio") if _language(s)}
    return langs


def _sort_key(stream: Stream, main: set[str]) -> tuple[int, str, int]:
    lang = _language(stream)
    rank = 0 if lang == "Français" else 1 if lang == "Anglais" else 2 if lang in main else 3
    if not lang:
        rank = 4
    return rank, lang, int(stream.get("Index", 0))


def audio_options(source: dict[str, Any]) -> list[tuple[str, int]]:
    """(name, Jellyfin Index) of the audio tracks: French, English, then the others."""
    streams = _streams(source, "Audio")
    labels = _labels(streams)
    main = _main_languages(source)
    streams.sort(key=lambda s: _sort_key(s, main))
    return [(labels[int(s["Index"])], int(s["Index"])) for s in streams]


def subtitle_options(source: dict[str, Any]) -> list[tuple[str, int | None]]:
    """'Aucun' (None) first, then French, English, the audio languages, then the others
    (`secondary_subtitles`) in alphabetical order."""
    streams = _streams(source, "Subtitle")
    labels = _labels(streams)
    main = _main_languages(source)
    streams.sort(key=lambda s: _sort_key(s, main))
    opts: list[tuple[str, int | None]] = [("Aucun", None)]
    opts += [(labels[int(s["Index"])], int(s["Index"])) for s in streams]
    return opts


def secondary_subtitles(source: dict[str, Any]) -> set[int]:
    """Indexes of the subtitles in other languages, shown under « Autres langues… ».

    Empty when there are only a few of them (no point in hiding 2 tracks)."""
    main = _main_languages(source)
    others = {int(s["Index"]) for s in _streams(source, "Subtitle") if _language(s) not in main}
    return others if len(others) > 3 else set()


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


def next_episode(episodes: list[Item], current_id: str) -> Item | None:
    """Episode after `current_id` in a series' episode list (seasons in order).

    Specials (season 0) are skipped unless the current episode is one.
    """
    ids = [e.get("Id") for e in episodes]
    if current_id not in ids:
        return None
    pos = ids.index(current_id)
    in_specials = episodes[pos].get("ParentIndexNumber") == 0
    for ep in episodes[pos + 1 :]:
        if in_specials or ep.get("ParentIndexNumber") != 0:
            return ep
    return None
