"""Seerr client: sign-in without a password, sessions, requests and decisions."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
import respx

from jellyplayer import seerr
from jellyplayer.api import JellyfinClient
from jellyplayer.seerr import Refused, SeerrClient, SeerrError
from tests.fakes import FakeSeerr

JELLYFIN = "http://jellyfin.test"


@pytest.fixture
def server() -> FakeSeerr:
    return FakeSeerr()


def client(server: FakeSeerr, user: str = "u1", cookie: str = "") -> SeerrClient:
    return SeerrClient("seerr.test/", server.jellyfin(user), cookie=cookie,
                       transport=httpx.MockTransport(server.answer))


def test_address_next_to_jellyfin() -> None:
    assert seerr.guess_address("http://jellyfin.example.lan") == "http://seerr.example.lan"
    assert seerr.guess_address("https://media.example.org/jf") == "http://media.example.org:5055"
    assert seerr.guess_address("") == "http://seerr.local:5055"


@respx.mock
def test_the_code_is_approved_as_oneself() -> None:
    route = respx.post(f"{JELLYFIN}/QuickConnect/Authorize").respond(json=True)
    JellyfinClient(JELLYFIN, device_id="d", token="T", user_id="u1").approve_code("123456")
    assert dict(route.calls.last.request.url.params) == {"code": "123456", "userId": "u1"}


def test_the_session_is_used_again(server: FakeSeerr) -> None:
    first = client(server)
    assert first.person()["id"] == 1 and first.decides
    first.search("film")
    again = client(server, cookie=first.cookie)
    assert again.person()["id"] == 1
    assert server.sign_ins == 1


def test_a_session_never_goes_to_somebody_else(server: FakeSeerr) -> None:
    admin = client(server)
    admin.person()
    lea = client(server, "u2", cookie=admin.cookie)
    assert lea.person()["id"] == 2 and not lea.decides
    assert lea.cookie != admin.cookie
    assert admin.waiting_count() == 1  # still the administrator's


def test_signs_in_again_when_the_session_has_ended(server: FakeSeerr) -> None:
    admin = client(server)
    admin.person()
    server.sessions.clear()
    assert admin.waiting_count() == 1
    assert server.sign_ins == 2


def test_a_missing_right_does_not_sign_in_again(server: FakeSeerr) -> None:
    lea = client(server, "u2")
    with pytest.raises(Refused, match="droit"):
        lea.decide(1, True)
    assert server.sign_ins == 1
    assert lea.waiting() == [] and lea.waiting_count() == 0


def test_requests_and_decisions(server: FakeSeerr) -> None:
    admin, lea = client(server), client(server, "u2")
    [waiting] = admin.waiting()
    assert (seerr.name_of(waiting), seerr.asked_by(waiting["request"])) == ("Film 7", "Léa")
    series = lea.title("tv", 3)
    lea.add(series, [1, 2])
    assert server.sent[-1] == {"mediaType": "tv", "mediaId": 3, "seasons": [1, 2]}
    assert [t["id"] for t in lea.requested(mine=True)] == [3, 7]
    admin.decide(1, False)
    assert [t["id"] for t in admin.recent()] == [3, 7]  # the one that waits is first
    assert seerr.state_of(admin.title("movie", 7)["mediaInfo"]) == {
        "key": "declined", "label": "Refusée"}
    lea.add(lea.title("movie", 8), [])
    assert "seasons" not in server.sent[-1]


def test_search_sends_real_spaces(server: FakeSeerr) -> None:
    found = client(server).search("film 7 & co")
    assert found == [] and server.urls[-1].endswith("/search?query=film%207%20%26%20co&language=fr")
    assert [t["id"] for t in client(server).search("Film")] == [7, 8]  # people are left out


@pytest.mark.parametrize(("answer", "text"), [
    (httpx.Response(200, text="<html>"), r"Erreur de Seerr \(200\)"),
    (httpx.Response(500, json={"message": "Unable to retrieve"}), "Unable to retrieve"),
    (httpx.Response(404, json=["?"]), r"Erreur de Seerr \(404\)"),
])
def test_errors_are_told(server: FakeSeerr, answer: httpx.Response, text: str) -> None:
    c = client(server)
    c.person()
    server.next_answer = answer
    with pytest.raises(SeerrError, match=text):
        c.search("film")


def test_no_answer() -> None:
    def down(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no")

    c = SeerrClient("http://seerr.test", None, transport=httpx.MockTransport(down))
    with pytest.raises(SeerrError, match="ne répond pas"):
        c.search("film")


def test_categories(server: FakeSeerr) -> None:
    c = client(server)
    films, series = c.discover("trending/movie"), c.discover("trending/tv")
    assert [t["id"] for t in films.titles] == [7, 8] and [t["id"] for t in series.titles] == [3]
    assert "mediaType=tv" in server.urls[-1] and "/discover/trending?page=1" in server.urls[-1]
    assert films.more and not c.discover("trending/movie", 2).more
    c.discover("movies")
    assert server.urls[-1].endswith("/discover/movies?page=1")  # not only French productions
    genre = c.tiles("genreslider/movie")[0]
    assert genre["key"] == "movies/genre/28"
    assert c.discover(genre["key"]).name == "Films · Action"
    asked = len(server.urls)
    c.tiles("genreslider/movie")
    assert len(server.urls) == asked  # Seerr needs a while for the genres: asked once
    assert c.tiles("networks")[0]["key"] == "tv/network/213"


def test_picture_address() -> None:
    asked: list[str] = []

    def get(url: str, **_kw: Any) -> httpx.Response:
        asked.append(url)
        return httpx.Response(200, content=b"img", request=httpx.Request("GET", url))

    assert seerr.fetch_picture("/a.jpg", 342, get) == b"img"
    assert asked == ["https://image.tmdb.org/t/p/w342/a.jpg"]


