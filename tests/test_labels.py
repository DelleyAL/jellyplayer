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
        {"Index": 2, "Type": "Audio", "Language": "fre", "Codec": "ac3", "Channels": 6,
         "DisplayTitle": "VFF AC3 5.1 - French - Dolby Digital", "Title": "VFF AC3 5.1"},
        {"Index": 3, "Type": "Audio", "Language": "eng", "Codec": "dts", "Profile": "DTS-HD MA",
         "Channels": 8, "IsDefault": True},
        {"Index": 4, "Type": "Audio", "Language": "eng", "Codec": "ac3", "Channels": 2,
         "Title": "АС3 2.0 @ 192 kbps - Commentary with Director"},
        {"Index": 5, "Type": "Subtitle", "Language": "fre", "Codec": "PGSSUB", "IsForced": True,
         "DisplayTitle": "Français - Par défaut - PGSSUB"},
        {"Index": 6, "Type": "Subtitle", "Language": "rus", "Codec": "subrip",
         "Title": "Forced", "DisplayTitle": "Forced - Russian - Par défaut - SUBRIP"},
        {"Index": 7, "Type": "Subtitle", "Language": "fre", "Codec": "subrip",
         "Title": "Canadian", "DisplayTitle": "Canadian - French - SUBRIP"},
        {"Index": 8, "Type": "Subtitle", "Language": "eng", "Codec": "subrip", "Title": "SDH"},
        {"Index": 9, "Type": "Subtitle", "Language": "eng", "Codec": "PGSSUB", "Title": "SDH"},
        {"Index": 10, "Type": "Subtitle", "Language": "zho", "Codec": "subrip"},
        {"Index": 11, "Type": "Subtitle", "Language": "zho", "Codec": "subrip"},
    ],
}


def test_audio_names_are_french_without_codec_noise() -> None:
    assert lb.audio_options(SOURCE) == [
        ("Français — 5.1", 2),
        ("Anglais — 7.1 DTS-HD", 3),
        ("Anglais — commentaire — Stéréo", 4),
    ]


def test_subtitle_menu_has_one_line_per_language() -> None:
    assert lb.subtitle_options(SOURCE) == [
        ("Aucun", 5),  # only the parts in another language, in French
        ("Français", 0),  # the full text track, not the forced one nor « Canadian »
        ("Anglais — SDH", 8),  # text before image
        ("Chinois", 10),
        ("Russe — forcé", 6),  # the only one
    ]
    assert lb.secondary_subtitles(SOURCE) == set()  # only 2 other languages


def test_french_forced_subtitles_alone_are_what_aucun_shows() -> None:
    source = {"MediaStreams": [
        {"Index": 1, "Type": "Audio", "Language": "eng"},
        {"Index": 2, "Type": "Subtitle", "Language": "fre", "IsForced": True},
        {"Index": 3, "Type": "Subtitle"},
        {"Index": 4, "Type": "Subtitle"},
    ]}
    # unknown: maybe not the same language, both stay
    assert lb.subtitle_options(source) == [("Aucun", 2), ("Inconnu (1)", 3), ("Inconnu (2)", 4)]


def test_many_languages_go_under_other_languages() -> None:
    langs = ["ara", "ces", "dan", "fin", "ell"]
    source = {"MediaStreams": [
        {"Index": 0, "Type": "Audio", "Language": "jpn"},
        {"Index": 1, "Type": "Subtitle", "Language": "jpn"},
        {"Index": 2, "Type": "Subtitle", "Language": "fre"},
        *({"Index": 3 + n, "Type": "Subtitle", "Language": code} for n, code in enumerate(langs)),
    ]}
    names = [label for label, _ in lb.subtitle_options(source)]
    assert names == ["Aucun", "Français", "Japonais",
                     "Arabe", "Danois", "Finnois", "Grec", "Tchèque"]
    assert lb.secondary_subtitles(source) == {3, 4, 5, 6, 7}


def test_unknown_language() -> None:
    track = {"Index": 1, "Type": "Audio", "Language": "und", "Codec": "aac", "Channels": 2,
             "Title": "GPAC ISO Audio Handler"}
    assert lb.audio_options({"MediaStreams": [track]}) == [("Langue inconnue — Stéréo", 1)]


def test_ratings_tagline_people_trailers() -> None:
    item = {
        "CommunityRating": 6.84, "CriticRating": 72, "Taglines": ["", "Un héros naît"],
        "People": [{"Name": "Marc Webb", "Type": "Director"},
                   {"Name": "Andrew Garfield", "Type": "Actor", "Role": "Peter Parker"}],
        "RemoteTrailers": [
            {"Name": "Trailer 1", "Url": "https://y/1"},
            {"Name": "Bande annonce 2 - VF", "Url": "https://y/2"},
            {"Name": "doublon", "Url": "https://y/2"},
        ],
    }
    assert lb.ratings(item) == ["★ 6.8", "🍅 72 %"]
    assert lb.tagline(item) == "Un héros naît"
    assert lb.people_line(item, ("Director",)) == "Marc Webb"
    assert [p["Name"] for p in lb.cast(item)] == ["Andrew Garfield"]
    assert lb.trailers(item) == [("Bande annonce 2 - VF", "https://y/2"),
                                 ("Trailer 1", "https://y/1")]


def test_next_episode_skips_specials() -> None:
    eps = [
        {"Id": "s0e1", "ParentIndexNumber": 0},
        {"Id": "s1e1", "ParentIndexNumber": 1},
        {"Id": "s1e2", "ParentIndexNumber": 1},
        {"Id": "s0e2", "ParentIndexNumber": 0},
        {"Id": "s2e1", "ParentIndexNumber": 2},
    ]
    assert lb.next_episode(eps, "s1e1")["Id"] == "s1e2"
    assert lb.next_episode(eps, "s1e2")["Id"] == "s2e1"
    assert lb.next_episode(eps, "s0e1")["Id"] == "s1e1"
    assert lb.next_episode(eps, "s2e1") is None
    assert lb.next_episode(eps, "unknown") is None
