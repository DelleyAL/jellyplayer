"""Client of Seerr, where films and series that are not in the library can be requested
(no Qt dependency). Same rules as web/js/seerr.js, compared by tests/test_web_parity.py.

Every endpoint was checked against seerr-api.yml of Seerr 3.5.2.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import cache
from http.cookiejar import CookieJar, DefaultCookiePolicy
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

from jellyplayer.api import normalize_url
from jellyplayer.catalogue import NETWORKS, STUDIOS

log = logging.getLogger(__name__)

Title = dict[str, Any]  # a film or a series, as Seerr describes it, with its `mediaType`
TIMEOUT = httpx.Timeout(20.0, connect=5.0)
PICTURES = "https://image.tmdb.org/t/p"
WHITE = "_filter(duotone,ffffff,bababa)"  # of TMDB, for the logos: readable on a dark card
LAST_PAGE = 500  # TMDB gives no more
COOKIE = "connect.sid"

# MediaInfo.status
PENDING, PROCESSING, PARTIAL, AVAILABLE = 2, 3, 4, 5
# MediaRequest.status
WAITING, DECLINED = 1, 3
# User.permissions, a sum of these
ADMIN, MANAGE_REQUESTS = 2, 16


class SeerrError(Exception):
    """Not a JellyfinError: a refusal of Seerr must never sign the person out of Jellyfin."""


class Refused(SeerrError):
    """Seerr answers the same without a session and without the right to do something."""


@dataclass(frozen=True)
class Discovered:
    """One page of a category. `name`: of the genre, studio or network, when it is one."""

    titles: list[Title]
    more: bool
    name: str = ""


def guess_address(server_url: str) -> str:
    """Where Seerr probably is, next to Jellyfin."""
    parts = urlsplit(server_url)
    host = parts.hostname or ""
    if host.startswith("jellyfin."):
        return f"{parts.scheme}://seerr.{host[9:]}"
    return f"http://{host or 'seerr.local'}:5055"


class SeerrClient:
    """Seerr as the person signed in to `jellyfin` (a JellyfinClient). Safe to use from
    several threads. `cookie`: the session of the last visit, to be kept with the token."""

    def __init__(
        self,
        base_url: str,
        jellyfin: Any,
        *,
        cookie: str = "",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = normalize_url(base_url)
        self.jellyfin = jellyfin
        self.cookie = cookie
        self._me: dict[str, Any] | None = None
        self._genres: dict[str, list[dict[str, Any]]] = {}
        self._lock = threading.Lock()
        self._http = httpx.Client(
            timeout=TIMEOUT,
            transport=transport,
            # The session is sent by hand: two sign-ins would leave two cookies here.
            cookies=CookieJar(DefaultCookiePolicy(allowed_domains=[])),
        )

    def close(self) -> None:
        self._http.close()

    # -- plumbing ---------------------------------------------------------------

    def _ask(self, method: str, path: str, params: dict[str, Any], json: Any) -> Any:
        # Seerr refuses « + » for a space.
        query = "&".join(f"{k}={quote(str(v), safe='')}" for k, v in params.items())
        url = f"{self.base_url}/api/v1{path}{'?' + query if query else ''}"
        headers = {"Cookie": f"{COOKIE}={self.cookie}"} if self.cookie else {}
        try:
            resp = self._http.request(method, url, json=json, headers=headers)
        except (httpx.HTTPError, httpx.InvalidURL) as e:
            log.debug("Seerr : %s", e)
            raise SeerrError("Seerr ne répond pas.") from e
        fresh = [c.split(";", 1)[0].partition("=") for c in resp.headers.get_list("set-cookie")]
        self.cookie = next((value for name, _, value in fresh if name == COOKIE), self.cookie)
        try:
            data = resp.json() if resp.content else {}
        except ValueError:
            data = None  # a page, not an answer of Seerr
        if resp.is_error or data is None:
            message = data.get("message") if isinstance(data, dict) else None
            if resp.status_code in (401, 403):
                raise Refused(message or "Seerr refuse : ce compte n'en a pas le droit.")
            raise SeerrError(message or f"Erreur de Seerr ({resp.status_code})")
        return data

    def _request(self, method: str, path: str, *, json: Any = None, **params: Any) -> Any:
        self.person()
        used = self.cookie
        try:
            return self._ask(method, path, params, json)
        except Refused:
            with self._lock:
                if self.cookie == used:  # else another thread has just signed in again
                    if self._last_visit():
                        raise  # still signed in: it is the right that is missing
                    self._me = self._sign_in()
            return self._ask(method, path, params, json)

    # -- the person -------------------------------------------------------------

    def person(self) -> dict[str, Any]:
        """The Seerr account of the person watching, signed in when needed."""
        with self._lock:
            if self._me is None:
                self._me = self._last_visit() or self._sign_in()
            return self._me

    def _last_visit(self) -> dict[str, Any] | None:
        if not self.cookie:
            return None
        try:
            me = self._ask("GET", "/auth/me", {}, None)
        except SeerrError:
            return None
        return me if _plain(me.get("jellyfinUserId")) == _plain(self.jellyfin.user_id) else None

    def _sign_in(self) -> dict[str, Any]:
        """Without a password: Seerr asks Jellyfin for a code, which the person signed in here
        accepts at once (Quick Connect)."""
        # With the session of somebody else, Seerr would give that very session to this person.
        self.cookie = ""
        code = self._ask("POST", "/auth/jellyfin/quickconnect/initiate", {}, None)
        self.jellyfin.approve_code(code["code"])
        return self._ask(
            "POST", "/auth/jellyfin/quickconnect/authenticate", {}, {"secret": code["secret"]}
        )

    @property
    def decides(self) -> bool:
        """May this person accept the requests of the others?"""
        return decides(self.person())

    # -- titles -----------------------------------------------------------------

    def search(self, query: str) -> list[Title]:
        return _titles(self._request("GET", "/search", query=query, language="fr"))

    def discover(self, key: str, page: int = 1) -> Discovered:
        """`key`: one of catalogue.ROWS, or of `tiles`."""
        path, _, kind = key.partition("/") if key.startswith("trending/") else (key, "", "")
        params: dict[str, Any] = {"page": page}
        if key not in ("movies", "tv"):  # there, `language` would keep only French productions
            params["language"] = "fr"
        if kind:
            params["mediaType"] = kind
        answer = self._request("GET", f"/discover/{path}", **params)
        titles = [t for t in _titles(answer) if not kind or t["mediaType"] == kind]
        more = page < min(answer.get("totalPages") or 1, LAST_PAGE)
        return Discovered(titles, more, category_name(answer, key))

    def tiles(self, key: str) -> list[dict[str, Any]]:
        """The categories in a list of pictures (`is_tiles`): genres, studios or networks."""
        if key in ("studios", "networks"):
            return company_tiles(key)
        if key not in self._genres:
            genres = self._request("GET", f"/discover/{key}", language="fr")
            self._genres[key] = genre_tiles(key, genres)
        return self._genres[key]

    def title(self, kind: str, tmdb_id: int) -> Title:
        """A film or a series (`kind`: "movie" or "tv"), with its seasons and its state."""
        return {**self._request("GET", f"/{kind}/{tmdb_id}", language="fr"), "mediaType": kind}

    def _with_titles(self, requests: list[dict[str, Any]]) -> list[Title | None]:
        def load(request: dict[str, Any]) -> Title | None:
            media = request["media"]
            try:
                kind = request.get("type") or media["mediaType"]
                return {**self.title(kind, media["tmdbId"]), "request": request}
            except SeerrError:
                return None

        with ThreadPoolExecutor(max_workers=6) as pool:
            return list(pool.map(load, requests))

    # -- requests ---------------------------------------------------------------

    def requested(self, *, mine: bool, take: int = 20) -> list[Title]:
        """Titles requested, the newest first, each with its `request`: one's own, or all that
        this person may see (everybody's for those who decide)."""
        params: dict[str, Any] = {"take": take, "sort": "added"}
        if mine:
            params["requestedBy"] = self.person()["id"]
        requests: dict[int, dict[str, Any]] = {}
        for request in self._request("GET", "/request", **params).get("results") or []:
            requests.setdefault(request["media"]["tmdbId"], request)
        return [t for t in self._with_titles(list(requests.values())) if t]

    def recent(self) -> list[Title]:
        """For the home page: those that wait for a decision first."""
        found = self.requested(mine=not self.decides)
        return sorted(found, key=lambda t: not is_waiting(t["request"]))

    def waiting(self, take: int = 50) -> list[Title]:
        """What waits for a decision of this person, the oldest first, each with `request`."""
        if not self.decides:
            return []
        requests = self._request("GET", "/request", take=take, filter="pending", sort="added",
                                 sortDirection="asc").get("results") or []
        found = zip(requests, self._with_titles(requests), strict=True)
        return [t or {"id": r["media"]["tmdbId"], "mediaType": r.get("type"), "request": r}
                for r, t in found]

    def waiting_count(self) -> int:
        if not self.decides:
            return 0
        return int(self._request("GET", "/request/count").get("pending") or 0)

    def decide(self, request_id: int, accept: bool) -> None:
        """Accepts or refuses somebody's request."""
        self._request("POST", f"/request/{request_id}/{'approve' if accept else 'decline'}")

    def add(self, title: Title, seasons: list[int]) -> None:
        """`seasons`: season numbers, for a series."""
        body: dict[str, Any] = {"mediaType": title["mediaType"], "mediaId": title["id"]}
        if title["mediaType"] == "tv":
            body["seasons"] = seasons
        self._request("POST", "/request", json=body)


@cache
def _pictures() -> httpx.Client:
    """The same connections for every picture: a new one each time takes longer than the picture."""
    return httpx.Client(timeout=TIMEOUT)


def fetch_picture(
    path: str, width: int, get: Callable[..., httpx.Response] | None = None
) -> bytes:
    """A picture of TMDB, which Seerr only names. `width`: one of theirs (185, 342, 500, 1280)."""
    get = get or _pictures().get
    return get(f"{PICTURES}/w{width}{path}", timeout=TIMEOUT).raise_for_status().content


def _plain(user_id: str | None) -> str:
    return (user_id or "").replace("-", "").lower()


def _titles(page: dict[str, Any]) -> list[Title]:
    return [t for t in page.get("results") or [] if t.get("mediaType") in ("movie", "tv")]


# -- what to show ---------------------------------------------------------------


def is_tiles(key: str) -> bool:
    """Does this category hold others, shown as pictures?"""
    return key in ("studios", "networks") or key.startswith("genreslider/")


def genre_tiles(key: str, genres: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each genre with a picture that no genre before it has: they often share their titles."""
    path = "tv" if key.endswith("/tv") else "movies"
    used: set[str] = set()
    out = []
    for genre in genres:
        pictures = genre.get("backdrops") or []
        picture = next((p for p in pictures if p not in used), pictures[0] if pictures else None)
        if picture:
            used.add(picture)
        out.append({"key": f"{path}/genre/{genre['id']}", "name": genre["name"],
                    "picture": picture, "logo": False})
    return out


def company_tiles(key: str) -> list[dict[str, Any]]:
    path, companies = (("movies/studio", STUDIOS) if key == "studios"
                       else ("tv/network", NETWORKS))
    return [{"key": f"{path}/{number}", "name": name, "picture": WHITE + logo, "logo": True}
            for number, name, logo in companies]


def category_name(answer: dict[str, Any], key: str) -> str:
    """Title of the page of a genre, a studio or a network."""
    genre = (answer.get("genre") or {}).get("name")
    if genre:
        return f"{'Séries' if key.startswith('tv/') else 'Films'} · {genre}"
    return (answer.get("studio") or answer.get("network") or {}).get("name") or ""


def decides(me: dict[str, Any]) -> bool:
    return bool((me.get("permissions") or 0) & (ADMIN | MANAGE_REQUESTS))


def is_waiting(request: dict[str, Any]) -> bool:
    return request.get("status") == WAITING


def name_of(title: Title) -> str:
    return title.get("title") or title.get("name") or ""


def year_of(title: Title) -> str:
    return (title.get("releaseDate") or title.get("firstAirDate") or "")[:4]


def asked_by(request: dict[str, Any]) -> str:
    who = request.get("requestedBy") or {}
    return who.get("displayName") or who.get("username") or "quelqu'un"


def asked_for(request: dict[str, Any], kind: str) -> str:
    """« Film », « Saisons 1, 2 »: what a request is about."""
    if kind == "movie":
        return "Film"
    numbers = sorted(s["seasonNumber"] for s in request.get("seasons") or [])
    if len(numbers) > 1:
        return f"Saisons {', '.join(map(str, numbers))}"
    return f"Saison {numbers[0] if numbers else '?'}"


def downloaded(info: dict[str, Any] | None) -> int | None:
    """Download progress in %, or None when nothing is downloading."""
    files = [d for d in (info or {}).get("downloadStatus") or [] if d["size"] > 0]
    size = sum(d["size"] for d in files)
    if not size:
        return None
    return int(100 * (size - sum(d["sizeLeft"] for d in files)) / size + 0.5)


def state_of(info: dict[str, Any] | None) -> dict[str, str] | None:
    """State of a title, for its poster and its page; None when never requested."""
    info = info or {}
    status = info.get("status")
    if status == AVAILABLE:
        return {"key": "available", "label": "Disponible"}
    percent = downloaded(info)
    if percent is not None:
        return {"key": "download", "label": f"⬇\ufe0e {percent}\u00a0%"}
    if status == PROCESSING:
        return {"key": "accepted", "label": "Acceptée"}
    if status == PENDING:
        return {"key": "pending", "label": "En attente"}
    if status == PARTIAL:
        return {"key": "partial", "label": "En partie"}
    requests = info.get("requests") or []
    if requests and requests[-1].get("status") == DECLINED:
        return {"key": "declined", "label": "Refusée"}
    return None


def seasons_of(title: Title) -> list[dict[str, Any]]:
    """Seasons of a series (without the specials): number, episodes, state."""
    info = title.get("mediaInfo") or {}
    asked = {s["seasonNumber"] for r in info.get("requests") or []
             if r.get("status") != DECLINED for s in r.get("seasons") or []}
    states = {s["seasonNumber"]: s.get("status") for s in reversed(info.get("seasons") or [])}
    out = []
    for season in title.get("seasons") or []:
        number = season["seasonNumber"]
        if number <= 0:
            continue
        state = state_of({"status": states.get(number)})
        if state is None and number in asked:
            state = state_of({"status": PENDING})
        out.append({"number": number, "episodes": season.get("episodeCount"), "state": state})
    return out
