from jellyplayer.ui import labels as lb

H = 10_000_000 * 3600


def test_fmt_runtime() -> None:
    assert lb.fmt_runtime(int(1.5 * H)) == "1 h 30 min"
    assert lb.fmt_runtime(2 * H) == "2 h"
    assert lb.fmt_runtime(47 * 60 * 10_000_000) == "47 min"
    assert lb.fmt_runtime(None) == ""


def test_episode_titles_depend_on_context() -> None:
    ep = {"Type": "Episode", "Name": "Pilote", "SeriesName": "Dark",
          "ParentIndexNumber": 1, "IndexNumber": 3, "RunTimeTicks": H}
    assert lb.card_title(ep) == "Dark"
    assert lb.card_subtitle(ep) == "S01E03 · Pilote"
    assert lb.card_title(ep, "season") == "3. Pilote"
    assert lb.card_subtitle(ep, "season") == "1 h"
    assert lb.playback_title(ep) == "Dark — S01E03 — Pilote"


def test_series_years() -> None:
    assert lb.series_years({"ProductionYear": 2017, "EndDate": "2020-06-27"}) == "2017–2020"
    assert lb.series_years({"ProductionYear": 2022, "Status": "Continuing"}) == "Depuis 2022"
    assert lb.series_years({"ProductionYear": 2020, "EndDate": "2020-01-01"}) == "2020"
    assert lb.series_years({}) == ""


def test_progress_and_remaining() -> None:
    item = {"RunTimeTicks": 2 * H, "UserData": {"PlaybackPositionTicks": H // 2}}
    assert lb.progress(item) == 0.25
    assert lb.remaining_label(item) == "Reste 1 h 30 min"
    assert lb.resume_seconds(item) == 1800
    assert lb.progress({"UserData": {"PlayedPercentage": 40.0}}) == 0.4
    played = {"RunTimeTicks": H, "UserData": {"Played": True, "PlaybackPositionTicks": 10}}
    assert lb.progress(played) == 0.0
    assert lb.is_played(played)


def test_meta_line() -> None:
    movie = {"Type": "Movie", "ProductionYear": 2021, "RunTimeTicks": int(2.6 * H),
             "CommunityRating": 7.93, "OfficialRating": "12"}
    assert lb.meta_line(movie) == "2021 · 2 h 36 min · ★ 7.9 · 12"
    series = {"Type": "Series", "ProductionYear": 2017, "EndDate": "2020-06-27",
              "RunTimeTicks": H}
    assert lb.meta_line(series) == "2017–2020"


SOURCE = {
    "MediaStreams": [
        {"Index": 0, "Type": "Subtitle", "Language": "fre", "Codec": "subrip",
         "IsExternal": True},
        {"Index": 1, "Type": "Video"},
        {"Index": 2, "Type": "Audio", "DisplayTitle": "Français - AC3 5.1"},
        {"Index": 3, "Type": "Audio", "DisplayTitle": "English - DTS", "IsDefault": True},
        {"Index": 4, "Type": "Subtitle", "DisplayTitle": "Français - PGS", "IsForced": True},
    ],
}


def test_track_options() -> None:
    assert lb.audio_options(SOURCE) == [("Français - AC3 5.1", 2), ("English - DTS", 3)]
    assert lb.subtitle_options(SOURCE) == [
        ("Aucun", None),
        ("Français — SUBRIP (externe)", 0),
        ("Français - PGS (forcé)", 4),
    ]


def test_default_tracks_follow_server_then_flags() -> None:
    assert lb.default_audio_index(SOURCE) == 3  # IsDefault
    assert lb.default_audio_index({**SOURCE, "DefaultAudioStreamIndex": 2}) == 2
    assert lb.default_audio_index({**SOURCE, "DefaultAudioStreamIndex": 9}) == 3  # unknown
    assert lb.default_subtitle_index(SOURCE) is None
    assert lb.default_subtitle_index({**SOURCE, "DefaultSubtitleStreamIndex": -1}) is None
    assert lb.default_subtitle_index({**SOURCE, "DefaultSubtitleStreamIndex": 4}) == 4
    assert lb.default_audio_index({"MediaStreams": []}) is None
