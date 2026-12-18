"""Mapping mpv tracks <-> Jellyfin MediaStreams, on real layouts seen on the server."""

from jellyplayer import tracks as tr

# Tron (1982): no external subtitle -> ff-index == Jellyfin Index.
TRON_STREAMS = [
    {"Index": 0, "Type": "Video"},
    {"Index": 1, "Type": "Audio", "Language": "fra"},
    {"Index": 2, "Type": "Audio", "Language": "eng"},
    {"Index": 3, "Type": "Subtitle", "Language": "fra"},
    {"Index": 4, "Type": "Subtitle", "Language": "eng"},
]
TRON_TRACKS = [
    {"type": "video", "id": 1, "ff-index": 0, "selected": True},
    {"type": "audio", "id": 1, "ff-index": 1, "lang": "fr", "selected": True},
    {"type": "audio", "id": 2, "ff-index": 2, "lang": "en", "selected": False},
    {"type": "sub", "id": 1, "ff-index": 3, "lang": "fr", "selected": False},
    {"type": "sub", "id": 2, "ff-index": 4, "lang": "en", "selected": False},
]

# Avatar : La Voie de l'eau: external FR .srt listed first by Jellyfin -> shift by 1.
AVATAR_STREAMS = [
    {"Index": 0, "Type": "Subtitle", "Language": "fra", "IsExternal": True},
    {"Index": 1, "Type": "Video"},
    {"Index": 2, "Type": "Audio", "Language": "eng"},
    {"Index": 3, "Type": "Subtitle", "Language": "eng"},
]
AVATAR_TRACKS = [
    {"type": "video", "id": 1, "ff-index": 0, "selected": True},
    {"type": "audio", "id": 1, "ff-index": 1, "lang": "eng", "selected": True},
    {"type": "sub", "id": 1, "ff-index": 2, "lang": "eng", "selected": True},
]


def test_no_external_identity() -> None:
    for t in TRON_TRACKS:
        assert tr.jellyfin_index(TRON_STREAMS, TRON_TRACKS, t) == t["ff-index"]


def test_external_subtitle_shifts_embedded_indexes() -> None:
    got = [tr.jellyfin_index(AVATAR_STREAMS, AVATAR_TRACKS, t) for t in AVATAR_TRACKS]
    assert got == [1, 2, 3]


def test_selected_indexes() -> None:
    assert tr.selected_jellyfin_index(TRON_STREAMS, TRON_TRACKS, "audio") == 1
    assert tr.selected_jellyfin_index(TRON_STREAMS, TRON_TRACKS, "sub") is None
    assert tr.selected_jellyfin_index(AVATAR_STREAMS, AVATAR_TRACKS, "audio") == 2
    assert tr.selected_jellyfin_index(AVATAR_STREAMS, AVATAR_TRACKS, "sub") == 3


def test_mpv_track_id_reverse_mapping() -> None:
    assert tr.mpv_track_id(TRON_STREAMS, TRON_TRACKS, 2) == 2  # English audio -> aid 2
    assert tr.mpv_track_id(TRON_STREAMS, TRON_TRACKS, 4) == 2  # English sub -> sid 2
    assert tr.mpv_track_id(AVATAR_STREAMS, AVATAR_TRACKS, 3) == 1  # embedded eng sub
    assert tr.mpv_track_id(AVATAR_STREAMS, AVATAR_TRACKS, 0) is None  # external: not loaded


def test_external_mpv_track_is_not_mapped() -> None:
    ext = {"type": "sub", "id": 2, "external": True, "selected": True}
    assert tr.jellyfin_index(AVATAR_STREAMS, [*AVATAR_TRACKS, ext], ext) is None


def test_fallback_by_rank_when_offset_does_not_match() -> None:
    # Attachment (font) stream in the file before the subtitles: ff-index jumps,
    # Jellyfin does not list it in MediaStreams.
    streams = [
        {"Index": 0, "Type": "Video"},
        {"Index": 1, "Type": "Audio"},
        {"Index": 2, "Type": "Subtitle"},
    ]
    tracks = [
        {"type": "video", "id": 1, "ff-index": 0},
        {"type": "audio", "id": 1, "ff-index": 1},
        {"type": "sub", "id": 1, "ff-index": 3, "selected": True},
    ]
    assert tr.selected_jellyfin_index(streams, tracks, "sub") == 2


def test_unknown_types_and_missing_ff_index() -> None:
    assert tr.jellyfin_index(TRON_STREAMS, [], {"type": "video", "id": 1}) is None
    assert tr.jellyfin_index(TRON_STREAMS, [], {"type": "attachment", "ff-index": 9}) is None


# The external FR .srt of Avatar once loaded in mpv with `sub-add <url>`.
SRT_URL = "http://jellyfin.test/Videos/it/src/Subtitles/0/Stream.srt"
AVATAR_TRACKS_WITH_EXTERNAL = [
    *AVATAR_TRACKS[:2],
    {"type": "sub", "id": 1, "ff-index": 2, "lang": "eng", "selected": False},
    {"type": "sub", "id": 2, "external": True, "external-filename": SRT_URL, "selected": True},
]


def test_external_subtitle_mapped_by_url() -> None:
    ext = {SRT_URL: 0}
    tracks = AVATAR_TRACKS_WITH_EXTERNAL
    assert tr.jellyfin_index(AVATAR_STREAMS, tracks, tracks[3], ext) == 0
    assert tr.selected_jellyfin_index(AVATAR_STREAMS, tracks, "sub", ext) == 0
    assert tr.mpv_track_id(AVATAR_STREAMS, tracks, 0, ext) == 2
    # embedded tracks keep the shifted mapping
    assert tr.mpv_track_id(AVATAR_STREAMS, tracks, 3, ext) == 1
    # without the url map the external track stays unmapped
    assert tr.jellyfin_index(AVATAR_STREAMS, tracks, tracks[3]) is None
