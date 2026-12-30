import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import respx

from jellyplayer import __version__, api

BASE = "http://jellyfin.test"


@pytest.fixture
def client() -> api.JellyfinClient:
    return api.JellyfinClient(
        BASE, device_id="dev-1", token="tok", user_id="u1", device_name="PC"
    )


def test_auth_header_with_token(client: api.JellyfinClient) -> None:
    assert client.auth_header() == (
        'MediaBrowser Client="JellyPlayer", Device="PC", DeviceId="dev-1", '
        f'Version="{__version__}", Token="tok"'
    )


def test_auth_header_without_token() -> None:
    c = api.JellyfinClient(BASE, device_id="dev-1", device_name='P"C')
    assert c.auth_header() == (
        'MediaBrowser Client="JellyPlayer", Device="PC", DeviceId="dev-1", '
        f'Version="{__version__}"'
    )


@respx.mock
def test_requests_use_only_authorization_header(client: api.JellyfinClient) -> None:
    route = respx.get(f"{BASE}/UserViews").mock(
        return_value=httpx.Response(200, json={"Items": [{"Id": "lib"}]})
    )
    assert client.user_views() == [{"Id": "lib"}]
    req = route.calls.last.request
    assert req.headers["Authorization"] == client.auth_header()
    for legacy in ("X-Emby-Token", "X-Emby-Authorization", "X-MediaBrowser-Token"):
        assert legacy not in req.headers
    assert "api_key" not in str(req.url).lower()
    assert req.url.params["userId"] == "u1"


@respx.mock
def test_authenticate_ok() -> None:
    c = api.JellyfinClient(BASE, device_id="dev-1", device_name="PC")
    route = respx.post(f"{BASE}/Users/AuthenticateByName").mock(
        return_value=httpx.Response(200, json={"AccessToken": "new", "User": {"Id": "u9"}})
    )
    assert c.authenticate("alice", "pw") == ("new", "u9")
    assert json.loads(route.calls.last.request.content) == {"Username": "alice", "Pw": "pw"}
    assert c.token == "new" and c.user_id == "u9"
    assert 'Token="new"' in c.auth_header()


@respx.mock
def test_authenticate_401() -> None:
    c = api.JellyfinClient(BASE, device_id="dev-1")
    respx.post(f"{BASE}/Users/AuthenticateByName").mock(return_value=httpx.Response(401))
    with pytest.raises(api.AuthError):
        c.authenticate("alice", "bad")


@pytest.fixture(autouse=True)
def no_retry_sleep(monkeypatch) -> None:
    monkeypatch.setattr(api.time, "sleep", lambda _s: None)


@respx.mock
def test_connect_error_is_retried(client: api.JellyfinClient) -> None:
    route = respx.post(f"{BASE}/Sessions/Playing/Progress").mock(
        side_effect=[httpx.ConnectError("getaddrinfo failed"), httpx.Response(204)]
    )
    client.report_progress("it", "s1", "ps", position_ticks=1, is_paused=False)
    assert route.call_count == 2


@respx.mock
def test_connect_error_gives_up_after_retries(client: api.JellyfinClient) -> None:
    route = respx.get(f"{BASE}/UserViews").mock(side_effect=httpx.ConnectError("down"))
    with pytest.raises(api.JellyfinError, match="injoignable"):
        client.user_views()
    assert route.call_count == 1 + len(api.CONNECT_RETRY_DELAYS)


@respx.mock
def test_timeout_is_not_retried(client: api.JellyfinClient) -> None:
    route = respx.get(f"{BASE}/UserViews").mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(api.JellyfinError, match="Délai"):
        client.user_views()
    assert route.call_count == 1


@respx.mock
def test_404_and_network_errors(client: api.JellyfinClient) -> None:
    respx.get(f"{BASE}/Items/nope").mock(return_value=httpx.Response(404))
    with pytest.raises(api.NotFoundError):
        client.item("nope")
    respx.get(f"{BASE}/System/Info/Public").mock(side_effect=httpx.ConnectError("boom"))
    with pytest.raises(api.JellyfinError, match="injoignable"):
        client.public_info()


@respx.mock
def test_logout(client: api.JellyfinClient) -> None:
    route = respx.post(f"{BASE}/Sessions/Logout").mock(return_value=httpx.Response(204))
    client.logout()
    assert route.called
    assert client.token is None


@respx.mock
def test_items_params(client: api.JellyfinClient) -> None:
    route = respx.get(f"{BASE}/Items").mock(
        return_value=httpx.Response(200, json={"Items": [], "TotalRecordCount": 0})
    )
    client.items(
        "p1",
        recursive=True,
        include_item_types=["Movie", "Series"],
        sort_by=["SortName"],
        sort_order="Ascending",
        fields=["Overview"],
    )
    params = route.calls.last.request.url.params
    assert params["userId"] == "u1"
    assert params["parentId"] == "p1"
    assert params["recursive"] == "true"
    assert params["includeItemTypes"] == "Movie,Series"
    assert params["sortBy"] == "SortName"
    assert params["sortOrder"] == "Ascending"
    assert params["fields"] == "Overview"
    assert "searchTerm" not in params


@respx.mock
def test_playback_info(client: api.JellyfinClient) -> None:
    respx.get(f"{BASE}/Items/it/PlaybackInfo").mock(
        return_value=httpx.Response(
            200,
            json={
                "PlaySessionId": "ps",
                "MediaSources": [
                    {"Id": "s1", "MediaStreams": [{"Index": 0, "Type": "Video"}]},
                    {"Id": "s2", "MediaStreams": []},
                ],
            },
        )
    )
    info = client.playback_info("it")
    assert info.play_session_id == "ps"
    assert info.source()["Id"] == "s1"
    assert info.source("s2")["Id"] == "s2"
    with pytest.raises(api.NotFoundError):
        info.source("zz")


def test_stream_url(client: api.JellyfinClient) -> None:
    url = client.stream_url("it", "s1")
    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == f"{BASE}/Videos/it/stream"
    assert parse_qs(parts.query) == {"static": ["true"], "mediaSourceId": ["s1"]}


def test_stream_url_api_key_fallback(client: api.JellyfinClient) -> None:
    q = parse_qs(urlsplit(client.stream_url("it", "s1", api_key=True)).query)
    assert q["ApiKey"] == ["tok"]
    assert "api_key" not in q


def test_mpv_auth_header_has_no_comma(client: api.JellyfinClient) -> None:
    header = client.mpv_auth_header()
    assert header == 'Authorization: MediaBrowser Token="tok"'
    assert "," not in header


@respx.mock
def test_report_start_and_stopped(client: api.JellyfinClient) -> None:
    start = respx.post(f"{BASE}/Sessions/Playing").mock(return_value=httpx.Response(204))
    stop = respx.post(f"{BASE}/Sessions/Playing/Stopped").mock(return_value=httpx.Response(204))
    client.report_start("it", "s1", "ps", position_ticks=5, audio_stream_index=1)
    client.report_stopped("it", "s1", "ps", position_ticks=api.seconds_to_ticks(1200))
    body = json.loads(start.calls.last.request.content)
    assert body["PlayMethod"] == "DirectPlay"
    assert body["ItemId"] == "it" and body["MediaSourceId"] == "s1"
    assert body["PlaySessionId"] == "ps"
    assert body["PositionTicks"] == 5 and body["AudioStreamIndex"] == 1
    assert body["SubtitleStreamIndex"] == -1
    assert body["IsPaused"] is False
    assert json.loads(stop.calls.last.request.content)["PositionTicks"] == 12_000_000_000


@respx.mock
def test_report_progress(client: api.JellyfinClient) -> None:
    route = respx.post(f"{BASE}/Sessions/Playing/Progress").mock(
        return_value=httpx.Response(204)
    )
    client.report_progress(
        "it", "s1", "ps", position_ticks=42, is_paused=True,
        audio_stream_index=2, subtitle_stream_index=5,
    )
    body = json.loads(route.calls.last.request.content)
    assert body == {
        "ItemId": "it",
        "MediaSourceId": "s1",
        "PlaySessionId": "ps",
        "PlayMethod": "DirectPlay",
        "CanSeek": True,
        "IsPaused": True,
        "PositionTicks": 42,
        "AudioStreamIndex": 2,
        "SubtitleStreamIndex": 5,
    }


@respx.mock
def test_browse_endpoints(client: api.JellyfinClient) -> None:
    resume = respx.get(f"{BASE}/UserItems/Resume").mock(
        return_value=httpx.Response(200, json={"Items": [{"Id": "r"}]})
    )
    nextup = respx.get(f"{BASE}/Shows/NextUp").mock(
        return_value=httpx.Response(200, json={"Items": [{"Id": "n"}]})
    )
    latest = respx.get(f"{BASE}/Items/Latest").mock(
        return_value=httpx.Response(200, json=[{"Id": "l"}])
    )
    seasons = respx.get(f"{BASE}/Shows/s/Seasons").mock(
        return_value=httpx.Response(200, json={"Items": [{"Id": "season"}]})
    )
    episodes = respx.get(f"{BASE}/Shows/s/Episodes").mock(
        return_value=httpx.Response(200, json={"Items": [{"Id": "e"}]})
    )
    assert client.resume_items()[0]["Id"] == "r"
    assert client.next_up()[0]["Id"] == "n"
    assert client.latest("lib")[0]["Id"] == "l"
    assert client.seasons("s")[0]["Id"] == "season"
    assert client.episodes("s", "season")[0]["Id"] == "e"
    assert resume.calls.last.request.url.params["mediaTypes"] == "Video"
    assert "seriesId" not in nextup.calls.last.request.url.params
    assert latest.calls.last.request.url.params["parentId"] == "lib"
    assert seasons.calls.last.request.url.params["userId"] == "u1"
    assert episodes.calls.last.request.url.params["seasonId"] == "season"


@respx.mock
def test_set_played(client: api.JellyfinClient) -> None:
    post = respx.post(f"{BASE}/UserPlayedItems/it").mock(
        return_value=httpx.Response(200, json={"Played": True})
    )
    delete = respx.delete(f"{BASE}/UserPlayedItems/it").mock(
        return_value=httpx.Response(200, json={"Played": False})
    )
    assert client.set_played("it", True) == {"Played": True}
    assert client.set_played("it", False) == {"Played": False}
    assert post.called and delete.called


@respx.mock
def test_favorite_and_forgotten_position(client: api.JellyfinClient) -> None:
    url = f"{BASE}/UserFavoriteItems/it"
    post = respx.post(url).mock(return_value=httpx.Response(200, json={"IsFavorite": True}))
    delete = respx.delete(url).mock(return_value=httpx.Response(200, json={"IsFavorite": False}))
    data = respx.post(f"{BASE}/UserItems/it/UserData").mock(
        return_value=httpx.Response(200, json={})
    )
    assert client.set_favorite("it", True) == {"IsFavorite": True}
    assert client.set_favorite("it", False) == {"IsFavorite": False}
    client.clear_resume("it")
    assert post.called and delete.called
    # Nothing else than the position: « seen » and « my list » must not change.
    assert data.calls.last.request.read().replace(b" ", b"") == b'{"PlaybackPositionTicks":0}'


@respx.mock
def test_get_bytes_keeps_query_string(client: api.JellyfinClient) -> None:
    route = respx.get(f"{BASE}/Items/it/Images/Primary").mock(
        return_value=httpx.Response(200, content=b"img")
    )
    url = client.image_url("it", tag="t1", max_height=330)
    assert client.get_bytes(url) == b"img"
    params = route.calls.last.request.url.params
    assert params["maxHeight"] == "330" and params["tag"] == "t1"
    with pytest.raises(api.JellyfinError):
        client.get_bytes("http://evil.test/x")


def test_subtitle_url(client: api.JellyfinClient) -> None:
    stream = {"Index": 0, "Codec": "subrip", "IsExternal": True}
    assert client.subtitle_url("it", "src", stream) == (
        f"{BASE}/Videos/it/src/Subtitles/0/Stream.srt"
    )
    assert client.subtitle_url("it", "src", {"Index": 4, "Codec": "ASS"}).endswith("/4/Stream.ass")


def test_ticks_conversions() -> None:
    assert api.seconds_to_ticks(1.5) == 15_000_000
    assert api.ticks_to_seconds(30_000_000) == 3.0
    assert api.ticks_to_seconds(None) == 0.0


def test_normalize_url() -> None:
    assert api.normalize_url(" jellyfin.local/ ") == "http://jellyfin.local"
    assert api.normalize_url("https://x:8920/") == "https://x:8920"


@respx.mock
def test_media_segments(client: api.JellyfinClient) -> None:
    route = respx.get(f"{BASE}/MediaSegments/ep1").mock(
        return_value=httpx.Response(200, json={"Items": [{"Type": "Outro", "StartTicks": 5}]})
    )
    assert client.media_segments("ep1", ["Outro"]) == [{"Type": "Outro", "StartTicks": 5}]
    assert route.calls.last.request.url.params.get_list("includeSegmentTypes") == ["Outro"]


@respx.mock
def test_subtitle_download_waits_long_for_extraction(client: api.JellyfinClient) -> None:
    route = respx.get(f"{BASE}/Videos/it/src/Subtitles/4/Stream.ass").mock(
        return_value=httpx.Response(200, content=b"[Script Info]")
    )
    stream = {"Index": 4, "Codec": "ass"}
    assert client.subtitle("it", "src", stream, timeout=321.0) == b"[Script Info]"
    req = route.calls.last.request
    assert req.headers["Authorization"].startswith("MediaBrowser ")
    assert req.extensions["timeout"]["read"] == 321.0  # not the 15 s default


@respx.mock
def test_subtitle_timeout_is_a_jellyfin_error(client: api.JellyfinClient) -> None:
    respx.get(f"{BASE}/Videos/it/src/Subtitles/3/Stream.srt").mock(
        side_effect=httpx.ReadTimeout("slow")
    )
    with pytest.raises(api.JellyfinError):
        client.subtitle("it", "src", {"Index": 3, "Codec": "subrip"})


@respx.mock
def test_discovery_params(client: api.JellyfinClient) -> None:
    items = respx.get(f"{BASE}/Items").mock(
        return_value=httpx.Response(200, json={"Items": [], "TotalRecordCount": 0})
    )
    client.items(recursive=True, genres=["Science-Fiction", "Action & Aventure"],
                 filters=["IsUnplayed"], image_types=["Backdrop"])
    params = items.calls.last.request.url.params
    assert params["genres"] == "Science-Fiction|Action & Aventure"
    assert params["filters"] == "IsUnplayed" and params["imageTypes"] == "Backdrop"

    similar = respx.get(f"{BASE}/Items/m1/Similar").mock(
        return_value=httpx.Response(200, json={"Items": [{"Id": "m2"}]})
    )
    assert client.similar("m1", limit=5) == [{"Id": "m2"}]
    assert similar.calls.last.request.url.params["limit"] == "5"



@respx.mock
def test_me_and_user_image_url() -> None:
    respx.get("http://srv/Users/Me").mock(
        return_value=httpx.Response(200, json={"Id": "u", "Name": "Noé"})
    )
    with api.JellyfinClient("http://srv", "d", "tok", "u") as c:
        assert c.me()["Name"] == "Noé"
        assert c.user_image_url("u", "a b") == "http://srv/UserImage?userId=u&tag=a+b"


@respx.mock
def test_tracks_kept_for_a_series(client: api.JellyfinClient) -> None:
    url = f"{BASE}/DisplayPreferences/s1"
    prefs = {"Id": "s1", "SortBy": "SortName", "CustomPrefs": {"other": "1"}}
    route = respx.get(url).mock(return_value=httpx.Response(200, json=prefs))
    sent = respx.post(url).mock(return_value=httpx.Response(204))
    assert client.series_tracks("s1") == {}
    assert dict(route.calls.last.request.url.params) == {"userId": "u1", "client": "JellyPlayer"}

    client.keep_series_tracks("s1", {"subtitle": None})
    body = json.loads(sent.calls.last.request.content)
    assert body["SortBy"] == "SortName" and body["CustomPrefs"]["other"] == "1"
    route.mock(return_value=httpx.Response(200, json=body))
    assert client.series_tracks("s1") == {"subtitle": None}

    client.keep_series_tracks("s1", {"audio": {"Language": "jpn"}})
    body = json.loads(sent.calls.last.request.content)
    assert json.loads(body["CustomPrefs"]["tracks"]) == {
        "subtitle": None, "audio": {"Language": "jpn"}}


@respx.mock
@pytest.mark.parametrize("stored", ["", "{", "[]", '{"audio": 3, "subtitle": "x"}'])
def test_unreadable_kept_tracks_count_as_none(client: api.JellyfinClient, stored: str) -> None:
    respx.get(f"{BASE}/DisplayPreferences/s1").mock(
        return_value=httpx.Response(200, json={"CustomPrefs": {"tracks": stored}})
    )
    assert client.series_tracks("s1") == {}
