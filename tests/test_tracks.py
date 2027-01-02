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


def test_local_copy_of_embedded_subtitle_wins() -> None:
    # Tron's English subtitle (Index 4) also loaded as a local file (SubtitlePrefetch).
    path = r"C:\Temp\jellyplayer-subs-x\4.srt"
    copy = {"type": "sub", "id": 3, "external": True, "external-filename": path,
            "selected": True}
    tracks = [*TRON_TRACKS, copy]
    ext = {path: 4}
    assert tr.mpv_track_id(TRON_STREAMS, tracks, 4, ext) == 3  # no network to show it
    assert tr.mpv_track_id(TRON_STREAMS, tracks, 3, ext) == 1  # not copied: embedded
    assert tr.selected_jellyfin_index(TRON_STREAMS, tracks, "sub", ext) == 4


# -- automatic choice VF / VO -----------------------------------------------------------


MULTI = [
    {"Index": 0, "Type": "Video"},
    {"Index": 1, "Type": "Audio", "Language": "fre", "IsDefault": True},
    {"Index": 2, "Type": "Audio", "Language": "eng", "IsOriginal": True},
    {"Index": 3, "Type": "Subtitle", "Language": "fre", "IsForced": True},
    {"Index": 4, "Type": "Subtitle", "Language": "fre", "IsHearingImpaired": True},
    {"Index": 5, "Type": "Subtitle", "Language": "fre"},
    {"Index": 6, "Type": "Subtitle", "Language": "eng"},
]


def test_vf_french_audio_and_forced_french_subtitles() -> None:
    assert tr.choose_streams(MULTI, "vf") == (1, 3)


def test_vo_original_audio_and_full_french_subtitles() -> None:
    # full French, not forced, hearing-impaired only as a last resort
    assert tr.choose_streams(MULTI, "vo") == (2, 5)


def test_vf_without_forced_subtitles_shows_none() -> None:
    streams = [s for s in MULTI if s["Index"] != 3]
    assert tr.choose_streams(streams, "vf") == (1, None)


def test_vf_without_french_audio_falls_back_to_english_with_french_subtitles() -> None:
    streams = [
        {"Index": 0, "Type": "Audio", "Language": "jpn", "IsDefault": True},
        {"Index": 1, "Type": "Audio", "Language": "eng"},
        {"Index": 2, "Type": "Subtitle", "Language": "fre"},
    ]
    assert tr.choose_streams(streams, "vf") == (1, 2)


def test_vo_without_original_flag_takes_the_non_french_track() -> None:
    streams = [
        {"Index": 0, "Type": "Audio", "Language": "fre", "IsDefault": True},
        {"Index": 1, "Type": "Audio", "Language": "eng"},
        {"Index": 2, "Type": "Subtitle", "Language": "fra", "IsForced": True},
    ]
    # only forced French subtitles: better than nothing with English audio
    assert tr.choose_streams(streams, "vo") == (1, 2)


def test_vo_without_original_flag_prefers_english_over_other_dubs() -> None:
    # The Amazing Spider-Man: Russian dubs first, English (with a commentary) after
    streams = [
        {"Index": 1, "Type": "Audio", "Language": "rus", "IsDefault": True},
        {"Index": 2, "Type": "Audio", "Language": "eng",
         "Title": "Commentary with Director"},
        {"Index": 3, "Type": "Audio", "Language": "eng", "Title": "DTS 5.1 - Original"},
        {"Index": 4, "Type": "Audio", "Language": "fre"},
    ]
    assert tr.choose_audio(streams, "vo") == 3
    flagged = [dict(s, IsOriginal=s["Index"] == 1) for s in streams]
    assert tr.choose_audio(flagged, "vo") == 1  # the original flag still wins
    no_english = [streams[0], streams[3]]
    assert tr.choose_audio(no_english, "vo") == 1  # else the first non-French one


def test_vo_anime_keeps_japanese_over_the_english_dub() -> None:
    streams = [
        {"Index": 1, "Type": "Audio", "Language": "fra"},
        {"Index": 2, "Type": "Audio", "Language": "eng"},
        {"Index": 3, "Type": "Audio", "Language": "jpn"},
    ]
    assert tr.choose_audio(streams, "vo") == 3
    assert tr.choose_audio(streams, "vf") == 1


def test_french_film_in_vo_keeps_french_audio_without_subtitles() -> None:
    streams = [
        {"Index": 0, "Type": "Audio", "Language": "fre"},
        {"Index": 1, "Type": "Subtitle", "Language": "fre"},
    ]
    assert tr.choose_streams(streams, "vo") == (0, None)
    assert tr.choose_streams([], "vf") == (None, None)


def test_forced_detected_from_title_and_no_subtitles_mode() -> None:
    # Casino Royale: forced French subtitles flagged only by their title
    streams = [
        {"Index": 1, "Type": "Audio", "Language": "fra", "IsDefault": True},
        {"Index": 2, "Type": "Audio", "Language": "eng"},
        {"Index": 3, "Type": "Subtitle", "Language": "fra", "Title": "Forced French subtitles"},
        {"Index": 4, "Type": "Subtitle", "Language": "eng"},
    ]
    assert tr.choose_streams(streams, "vf") == (1, 3)
    assert tr.choose_streams(streams, "vo") == (2, 3)  # no full French: forced ones
    assert tr.choose_streams(streams, "vo", "none") == (2, 3)


def test_subtitles_chosen_by_hand_come_before_the_preference() -> None:
    def sub(index: int, lang: str, title: str = "", **extra: object) -> tr.Stream:
        return {"Index": index, "Type": "Subtitle", "Language": lang, "Title": title, **extra}

    audio = {"Index": 1, "Type": "Audio", "Language": "fre"}
    streams = [audio, sub(2, "fre", IsForced=True), sub(3, "fre", "SDH", IsHearingImpaired=True),
               sub(4, "fra"), sub(5, "eng")]

    def choose(kept: tr.Stream | None, among: list[tr.Stream] = streams) -> int | None:
        return tr.choose_streams(among, "vf", "none", {"subtitle": kept})[1]

    assert choose(tr.memo(streams, 4)) == 4
    assert choose(tr.memo(streams, 3)) == 4  # a language is kept, not one of its tracks
    assert choose(tr.memo(streams, 2)) == 2  # as « Aucun » was kept by older versions
    assert choose(sub(9, "en")) == 5  # « en » is « eng »
    assert choose(sub(9, "ger")) == 2  # not in this episode: the usual rule
    # « Aucun »: only the parts in another language, whatever the audio
    assert choose(None) == 2
    assert choose(None, [audio, sub(4, "fra")]) is None
    assert choose(None, [{**audio, "Language": "eng"}, *streams[1:]]) == 2
    assert tr.subtitle_memo(streams, 2) is None
    assert tr.subtitle_memo(streams, None) is None
    assert tr.subtitle_memo(streams, 4) == {"Language": "fra"}
    assert tr.memo(streams, None) is None
    assert tr.memo(streams, 3) == {"Language": "fre", "Title": "SDH", "IsHearingImpaired": True}


def test_subtitles_follow_the_audio() -> None:
    french, english = 1, 2  # MULTI: #3 forced French, #5 full French, #6 English
    assert tr.subtitle_for(MULTI, french) == 3
    assert tr.subtitle_for(MULTI, english) == 5
    assert tr.subtitle_for(MULTI, french, "none") == 3
    assert tr.subtitle_for(MULTI, english, "none") == 3
    for audio in (french, english):
        assert tr.subtitle_for(MULTI, audio, "none", {"subtitle": {"Language": "fre"}}) == 5
        assert tr.subtitle_for(MULTI, audio, "none", {"subtitle": {"Language": "eng"}}) == 6
    forced = {"subtitle": {"Language": "fre", "IsForced": True}}
    assert tr.subtitle_for(MULTI, english, "none", forced) == 3


def test_language_chosen_by_hand_comes_before_the_preference() -> None:
    def audio(index: int, lang: str, title: str = "", **extra: object) -> tr.Stream:
        return {"Index": index, "Type": "Audio", "Language": lang, "Title": title, **extra}

    japanese = audio(2, "jpn")
    subs = {"Index": 5, "Type": "Subtitle", "Language": "fre"}
    moved = [audio(1, "jpn"), audio(2, "eng", IsDefault=True), audio(3, "fre"), subs]
    assert tr.choose_streams(moved, "vf") == (3, None)
    assert tr.choose_streams(moved, "vf", kept={"audio": japanese}) == (1, 5)
    # not in this episode: the usual rule
    assert tr.choose_streams(moved[1:], "vf", kept={"audio": japanese}) == (3, None)
    assert tr.same_language_audio(moved, {"Index": 1, "Type": "Audio"}) is None  # unknown
    # same title first, « fra » is « fre », never another commentary
    french = [audio(1, "fre", "Commentaires"), audio(2, "fre", "VFF"), audio(3, "fre", "VFQ")]
    assert tr.same_language_audio(french, audio(7, "fra", "VFQ")) == 3
    assert tr.same_language_audio(french, audio(7, "fra", "Stéréo")) == 2
    assert tr.same_language_audio(french[:1], audio(7, "fra", "VFF")) is None
