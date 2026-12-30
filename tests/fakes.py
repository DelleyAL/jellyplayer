"""In-memory stand-in for JellyfinClient: drives the UI in tests without a server."""

from __future__ import annotations

import copy
import json
import threading
from typing import Any

import httpx

from jellyplayer.api import AuthError, PlaybackInfo

BASE = "http://jellyfin.test"
H = 10_000_000 * 3600  # one hour in ticks


def _movie(i: int, name: str, year: int, **extra: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "Id": f"m{i:031d}",
        "Type": "Movie",
        "Name": name,
        "ProductionYear": year,
        "RunTimeTicks": int(1.9 * H),
        "CommunityRating": 7.0 + (i % 20) / 10,
        "OfficialRating": "12",
        "Genres": ["Science-fiction", "Aventure"],
        "Overview": f"Synopsis de {name}. " * 6,
        "ImageTags": {"Primary": f"p{i}"},
        "BackdropImageTags": [f"b{i}"],
        "UserData": {"Played": False, "PlaybackPositionTicks": 0},
        "Taglines": [f"L'accroche de {name}"],
        "People": [
            {"Name": "Réalisatrice", "Id": "p-dir", "Type": "Director"},
            {"Name": f"Acteur {i % 3}", "Id": f"p-actor{i % 3}", "Type": "Actor",
             "Role": "Héros", "PrimaryImageTag": f"pa{i % 3}"},
        ],
        "RemoteTrailers": [{"Name": f"{name} - Bande-annonce VF",
                            "Url": f"https://www.youtube.com/watch?v=t{i}"}],
    }
    item.update(extra)
    return item


def _streams() -> list[dict[str, Any]]:
    return [
        {"Index": 0, "Type": "Subtitle", "Codec": "subrip", "Language": "fre",
         "DisplayTitle": "Français (SRT externe)", "IsExternal": True},
        {"Index": 1, "Type": "Video", "Codec": "hevc", "DisplayTitle": "4K HEVC HDR"},
        {"Index": 2, "Type": "Audio", "Codec": "eac3", "Language": "fre",
         "DisplayTitle": "Français - E-AC3 5.1", "IsDefault": True},
        {"Index": 3, "Type": "Audio", "Codec": "truehd", "Language": "eng",
         "DisplayTitle": "English - TrueHD 7.1"},
        {"Index": 4, "Type": "Subtitle", "Codec": "pgssub", "Language": "fre",
         "DisplayTitle": "Français forcé - PGS", "IsForced": True},
        {"Index": 5, "Type": "Subtitle", "Codec": "pgssub", "Language": "fre",
         "DisplayTitle": "Français - PGS"},
    ]


class FakeClient:
    def __init__(self, base_url: str = BASE, device_id: str = "dev", token: str | None = "tok",
                 user_id: str | None = "u1", **_kw: Any) -> None:
        self.base_url = base_url
        self.device_id = device_id
        self.token = token
        self.user_id = user_id
        self.password = "secret"
        self.user_name = "Sam"
        self.user_image: str | None = None
        self.calls: list[tuple[str, Any]] = []
        self.fail_auth = False
        self.closed = False
        self._lock = threading.Lock()
        self.movies = [
            _movie(1, "Dune : Deuxième partie", 2024,
                   UserData={"Played": False, "PlaybackPositionTicks": int(0.55 * H),
                             "PlayedPercentage": 29.0}),
            _movie(2, "Blade Runner 2049", 2017, UserData={"Played": True}),
            _movie(3, "Interstellar", 2014),
            _movie(4, "Le Voyage de Chihiro", 2001),
            _movie(5, "Mad Max : Fury Road", 2015),
            _movie(6, "Arrival", 2016, ImageTags={}),  # no poster: placeholder
            _movie(7, "La La Land", 2016),
            _movie(8, "Oppenheimer", 2023),
            _movie(9, "Parasite", 2019),
            _movie(10, "Whiplash", 2014),
        ]
        self.series = [
            {"Id": f"s{i:031d}", "Type": "Series", "Name": name, "ProductionYear": year,
             "Status": status, "EndDate": end, "Overview": f"Résumé de {name}. " * 5,
             "Genres": ["Drame"], "CommunityRating": 8.4, "ImageTags": {"Primary": f"sp{i}"},
             "BackdropImageTags": [f"sb{i}"],
             "UserData": {"Played": False, "UnplayedItemCount": unplayed}}
            for i, (name, year, status, end, unplayed) in enumerate([
                ("Severance", 2022, "Continuing", None, 7),
                ("Dark", 2017, "Ended", "2020-06-27", 0),
                ("Le Bureau des légendes", 2015, "Ended", "2020-05-04", 12),
            ], start=1)
        ]
        self.series[1]["UserData"]["Played"] = True
        self.seasons_by_series: dict[str, list[dict[str, Any]]] = {}
        self.episodes_by_season: dict[str, list[dict[str, Any]]] = {}
        for s in self.series:
            seasons = []
            for n in (1, 2):
                sid = f"{s['Id']}-season{n}"
                seasons.append({"Id": sid, "Type": "Season", "Name": f"Saison {n}",
                                "IndexNumber": n, "SeriesId": s["Id"], "SeriesName": s["Name"],
                                "UserData": {"UnplayedItemCount": 3 if n == 2 else 0}})
                self.episodes_by_season[sid] = [
                    {"Id": f"{sid}-ep{e}", "Type": "Episode",
                     "Name": f"Épisode {e} de la saison {n}", "IndexNumber": e,
                     "ParentIndexNumber": n, "SeriesId": s["Id"], "SeriesName": s["Name"],
                     "SeasonId": sid, "RunTimeTicks": int(0.8 * H),
                     "SeriesPrimaryImageTag": s["ImageTags"]["Primary"],
                     "ImageTags": {"Primary": f"ep{n}{e}"},
                     "Overview": "Un épisode.",
                     "Chapters": [{"Name": "Épisode", "StartPositionTicks": 0},
                                  {"Name": "Credits", "StartPositionTicks": int(0.75 * H)}],
                     "UserData": {"Played": n == 1,
                                  "PlaybackPositionTicks": int(0.3 * H) if (n, e) == (2, 1) else 0,
                                  "PlayedPercentage": 37.0 if (n, e) == (2, 1) else None}}
                    for e in range(1, 6)
                ]
            self.seasons_by_series[s["Id"]] = seasons
        # Only Severance S02E01 is in progress.
        for s in self.series[1:]:
            for season in self.seasons_by_series[s["Id"]]:
                for ep in self.episodes_by_season[season["Id"]]:
                    ep["UserData"].update(PlaybackPositionTicks=0, PlayedPercentage=None)
        self.tracks: dict[str, dict[str, Any]] = {}  # series id -> tracks chosen by hand
        self.segments: dict[str, list[dict[str, Any]]] = {}  # item id -> media segments
        self.views = [
            {"Id": "lib-movies", "Name": "Films", "CollectionType": "movies"},
            {"Id": "lib-shows", "Name": "Séries", "CollectionType": "tvshows"},
            {"Id": "lib-music", "Name": "Musique", "CollectionType": "music"},
        ]

    # -- helpers ------------------------------------------------------------------------

    def _log(self, name: str, *args: Any) -> None:
        with self._lock:
            self.calls.append((name, args))

    def _check(self) -> None:
        if self.fail_auth:
            raise AuthError("Accès refusé (401)")

    def all_items(self) -> list[dict[str, Any]]:
        eps = [e for lst in self.episodes_by_season.values() for e in lst]
        return self.movies + self.series + eps

    def find(self, item_id: str) -> dict[str, Any]:
        for it in self.all_items():
            if it["Id"] == item_id:
                return it
        raise KeyError(item_id)

    # -- JellyfinClient API ---------------------------------------------------------------

    def close(self) -> None:
        self.closed = True

    def __enter__(self) -> FakeClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def public_info(self) -> dict[str, Any]:
        return {"ServerName": "nas", "Version": "12.4.0"}

    def authenticate(self, username: str, password: str) -> tuple[str, str]:
        self._log("authenticate", username)
        if password != self.password:
            raise AuthError("Accès refusé (401) sur /Users/AuthenticateByName")
        self.token, self.user_id = "new-token", "u1"
        return self.token, self.user_id

    def me(self) -> dict[str, Any]:
        self._check()
        return {"Id": self.user_id, "Name": self.user_name, "PrimaryImageTag": self.user_image}

    def user_image_url(self, user_id: str, tag: str) -> str:
        return f"{self.base_url}/UserImage?userId={user_id}&tag={tag}"

    def logout(self) -> None:
        self._log("logout")

    def user_views(self) -> list[dict[str, Any]]:
        self._check()
        return copy.deepcopy(self.views)

    def items(self, parent_id: str | None = None, **kw: Any) -> dict[str, Any]:
        self._check()
        self._log("items", parent_id, kw)
        if parent_id == "lib-movies":
            pool = self.movies
        elif parent_id == "lib-shows":
            pool = self.series
        else:
            pool = self.movies + self.series
        term = (kw.get("search_term") or "").casefold()
        if term:
            pool = [i for i in pool if term in i["Name"].casefold()]
        if kw.get("genres"):
            pool = [i for i in pool if set(kw["genres"]) & set(i.get("Genres") or [])]
        if kw.get("person_ids"):
            pool = [i for i in pool
                    if {p["Id"] for p in i.get("People") or []} & set(kw["person_ids"])]
        if "IsUnplayed" in (kw.get("filters") or []):
            pool = [i for i in pool if not (i.get("UserData") or {}).get("Played")]
        if "IsPlayed" in (kw.get("filters") or []):
            pool = [i for i in pool if (i.get("UserData") or {}).get("Played")]
        if "IsFavorite" in (kw.get("filters") or []):
            pool = [i for i in pool if (i.get("UserData") or {}).get("IsFavorite")]
        if kw.get("include_item_types"):
            pool = [i for i in pool if i["Type"] in kw["include_item_types"]]
        key = (kw.get("sort_by") or ["SortName"])[0]
        field = {"SortName": "Name", "ProductionYear": "ProductionYear",
                 "CommunityRating": "CommunityRating"}.get(key, "Name")
        pool = sorted(pool, key=lambda i: i.get(field) or 0 if field != "Name" else i["Name"],
                      reverse=kw.get("sort_order") == "Descending")
        start, limit = kw.get("start_index") or 0, kw.get("limit") or len(pool)
        return {"Items": copy.deepcopy(pool[start:start + limit]), "TotalRecordCount": len(pool)}

    def item(self, item_id: str) -> dict[str, Any]:
        self._check()
        self._log("item", item_id)
        it = copy.deepcopy(self.find(item_id))
        if it["Type"] in ("Movie", "Episode"):
            it["MediaSources"] = [{"Id": item_id, "Name": "Original", "Container": "mkv",
                                   "Size": 18 * 1024**3, "MediaStreams": _streams(),
                                   "DefaultAudioStreamIndex": 2, "DefaultSubtitleStreamIndex": 4}]
        return it

    def similar(self, item_id: str, limit: int = 16) -> list[dict[str, Any]]:
        self._check()
        self._log("similar", item_id)
        pool = self.movies if item_id.startswith("m") else self.series
        return copy.deepcopy([i for i in pool if i["Id"] != item_id][:limit])

    def resume_items(self, limit: int = 24) -> list[dict[str, Any]]:
        self._check()
        eps = [e for lst in self.episodes_by_season.values() for e in lst]
        items = [i for i in self.movies + eps if (i["UserData"].get("PlaybackPositionTicks") or 0)
                 and not i["UserData"].get("Played")]
        return copy.deepcopy(items[:limit])

    def next_up(self, limit: int = 24, series_id: str | None = None) -> list[dict[str, Any]]:
        self._check()
        out = []
        for s in self.series:
            if series_id and s["Id"] != series_id:
                continue
            for season in self.seasons_by_series[s["Id"]]:
                eps = [e for e in self.episodes_by_season[season["Id"]]
                       if not e["UserData"].get("Played")]
                if eps:
                    out.append(eps[0])
                    break
        return copy.deepcopy(out[:limit])

    def latest(self, parent_id: str, limit: int = 24) -> list[dict[str, Any]]:
        self._check()
        pool = self.movies if parent_id == "lib-movies" else self.series
        return copy.deepcopy(pool[::-1][:limit])

    def seasons(self, series_id: str) -> list[dict[str, Any]]:
        self._check()
        return copy.deepcopy(self.seasons_by_series.get(series_id, []))

    def episodes(self, series_id: str, season_id: str | None = None) -> list[dict[str, Any]]:
        self._check()
        if season_id is None:  # the whole series, seasons in order
            return copy.deepcopy([
                ep for sid, eps in self.episodes_by_season.items()
                if sid.startswith(f"{series_id}-season") for ep in eps
            ])
        return copy.deepcopy(self.episodes_by_season.get(season_id, []))

    def media_segments(self, item_id: str, types: list[str] | None = None) -> list[dict[str, Any]]:
        self._check()
        self._log("media_segments", item_id, types)
        return copy.deepcopy(self.segments.get(item_id, []))

    def set_played(self, item_id: str, played: bool) -> dict[str, Any]:
        self._check()
        self._log("set_played", item_id, played)
        it = self.find(item_id)
        it["UserData"]["Played"] = played
        if played:
            it["UserData"]["PlaybackPositionTicks"] = 0
        return copy.deepcopy(it["UserData"])

    def set_favorite(self, item_id: str, favorite: bool) -> dict[str, Any]:
        self._check()
        self._log("set_favorite", item_id, favorite)
        data = self.find(item_id)["UserData"]
        data["IsFavorite"] = favorite
        return copy.deepcopy(data)

    def clear_resume(self, item_id: str) -> None:
        self._check()
        self._log("clear_resume", item_id)
        self.find(item_id)["UserData"].update(PlaybackPositionTicks=0, PlayedPercentage=None)

    def image_url(self, item_id: str, image_type: str = "Primary", **kw: Any) -> str:
        return f"{self.base_url}/Items/{item_id}/Images/{image_type}?tag={kw.get('tag')}"

    def get_bytes(self, url: str) -> bytes:
        from tests.fakes_images import fake_image

        return fake_image(url)

    def series_tracks(self, series_id: str) -> dict[str, Any]:
        return dict(self.tracks.get(series_id, {}))

    def keep_series_tracks(self, series_id: str, changes: dict[str, Any]) -> None:
        self._log("keep_series_tracks", series_id, changes)
        self.tracks[series_id] = {**self.tracks.get(series_id, {}), **changes}

    def playback_info(self, item_id: str) -> PlaybackInfo:
        full = self.item(item_id)
        return PlaybackInfo("ps-1", full.get("MediaSources", []))

    def stream_url(self, item_id: str, media_source_id: str, **_kw: Any) -> str:
        return (
            f"{self.base_url}/Videos/{item_id}/stream?static=true&mediaSourceId={media_source_id}"
        )

    def mpv_auth_header(self) -> str:
        return 'Authorization: MediaBrowser Token="tok"'

    def subtitle_url(self, item_id: str, media_source_id: str, stream: dict[str, Any]) -> str:
        idx = stream["Index"]
        return f"{self.base_url}/Videos/{item_id}/{media_source_id}/Subtitles/{idx}/Stream.srt"

    def subtitle(self, item_id: str, media_source_id: str, stream: dict[str, Any]) -> bytes:
        self._log("subtitle", (item_id, media_source_id, stream["Index"]), {})
        return b"1\n00:00:01,000 --> 00:00:02,000\nBonjour\n"

    def report_start(self, *a: Any, **kw: Any) -> None:
        self._log("report_start", a, kw)

    def report_progress(self, *a: Any, **kw: Any) -> None:
        self._log("report_progress", a, kw)

    def report_stopped(self, *a: Any, **kw: Any) -> None:
        self._log("report_stopped", a, kw)


class FakeSeerr:
    """Answers like Seerr (`httpx.MockTransport`): u1 is its administrator, u2 (Léa) may only
    ask. One film of hers waits for a decision."""

    def __init__(self) -> None:
        self.users = {
            "u1": {"id": 1, "displayName": "Sam", "permissions": 2, "jellyfinUserId": "u1"},
            "u2": {"id": 2, "displayName": "Léa", "permissions": 32, "jellyfinUserId": "u2"},
        }
        self.sessions: dict[str, str] = {}
        self.sign_ins = 0
        self.approved = ""
        self.urls: list[str] = []
        self.sent: list[Any] = []
        self.next_answer: httpx.Response | None = None
        self.titles = {
            ("movie", 7): {"id": 7, "title": "Film 7", "releaseDate": "2024-05-01"},
            ("movie", 8): {"id": 8, "title": "Film 8", "releaseDate": "2025-05-01"},
            ("tv", 3): {"id": 3, "name": "Série 3", "firstAirDate": "2023-01-01",
                        "seasons": [{"seasonNumber": n, "episodeCount": 8} for n in range(4)]},
        }
        self.requests: list[dict[str, Any]] = []
        self._add("u2", {"mediaType": "movie", "mediaId": 7})

    def jellyfin(self, user_id: str) -> FakeClient:
        client = FakeClient(user_id=user_id)
        client.approve_code = lambda _code: setattr(self, "approved", user_id)  # type: ignore
        return client

    def _add(self, user: str, body: dict[str, Any]) -> None:
        self.requests.append({
            "id": len(self.requests) + 1, "type": body["mediaType"],
            "status": 2 if user == "u1" else 1, "requestedBy": self.users[user],
            "seasons": [{"seasonNumber": n} for n in body.get("seasons", [])],
            "media": {"tmdbId": body["mediaId"], "mediaType": body["mediaType"]},
        })

    def _title(self, kind: str, tmdb_id: int) -> dict[str, Any]:
        mine = [r for r in self.requests
                if (r["type"], r["media"]["tmdbId"]) == (kind, tmdb_id)]
        title = {**self.titles[kind, tmdb_id], "mediaType": kind}
        if mine:
            title["mediaInfo"] = {"status": {1: 2, 2: 3, 3: 1}[mine[-1]["status"]],
                                  "requests": mine}
        return title

    def _category(self, path: str, page: int) -> dict[str, Any]:
        """Two pages, the second one starting with the last title of the first one."""
        titles = [self._title(*key) for key in self.titles]
        only = {"movies": "movie", "tv": "tv"}.get(path.split("/")[2])
        found = [t for t in titles if only in (None, t["mediaType"])]
        more = {"id": 100, "mediaType": only or "tv", "name": "Encore", "title": "Encore"}
        answer = {"page": page, "totalPages": 2,
                  "results": found if page == 1 else [found[-1], more]}
        if "/genre/" in path:
            answer["genre"] = {"id": 28, "name": "Action"}
        return answer

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.urls.append(str(request.url))
        path = request.url.path.removeprefix("/api/v1")
        params = dict(request.url.params)
        body = json.loads(request.content) if request.content else {}
        if path.endswith("/initiate"):
            return httpx.Response(200, json={"code": "123456", "secret": "s"})
        cookie = request.headers.get("Cookie", "").removeprefix("connect.sid=")
        if path.endswith("/authenticate"):
            assert body == {"secret": "s"}
            self.sign_ins += 1
            sid = cookie if cookie in self.sessions else f"s{self.sign_ins}"
            self.sessions[sid] = self.approved  # as Seerr does: an open session changes hands
            return httpx.Response(200, json=self.users[self.approved],
                                  headers={"Set-Cookie": f"connect.sid={sid}; Path=/; HttpOnly"})
        user = self.sessions.get(cookie)
        if user is None:
            return httpx.Response(403, json={"status": 403, "error": "no permission"})
        if self.next_answer is not None:
            answer, self.next_answer = self.next_answer, None
            return answer
        return self._signed_in(user, request.method, path, params, body)

    def _signed_in(
        self, user: str, method: str, path: str, params: dict[str, str], body: Any
    ) -> httpx.Response:
        admin = user == "u1"
        if path == "/auth/me":
            return httpx.Response(200, json=self.users[user])
        if path == "/request/count":
            waiting = [r for r in self.requests if r["status"] == 1]
            return httpx.Response(200, json={"pending": len(waiting)})
        if path.startswith("/discover/genreslider/"):
            return httpx.Response(200, json=[
                {"id": 28, "name": "Action", "backdrops": ["/a.jpg", "/b.jpg"]},
                {"id": 35, "name": "Comédie", "backdrops": ["/a.jpg", "/b.jpg"]}])
        if path.startswith("/discover/"):
            return httpx.Response(200, json=self._category(path, int(params["page"])))
        if path == "/search":
            term = params.get("query", "").lower()
            found = [self._title(*key) for key, t in self.titles.items()
                     if term in (t.get("title") or t.get("name") or "").lower()]
            return httpx.Response(200, json={"results": [*found, {"mediaType": "person"}]})
        if path == "/request" and method == "POST":
            self.sent.append(body)
            self._add(user, body)
            return httpx.Response(201, json={})
        if path == "/request":
            mine = str(self.users[user]["id"])
            who = params.get("requestedBy") or (None if admin else mine)
            found = [r for r in self.requests if who in (None, str(r["requestedBy"]["id"]))
                     and (params.get("filter") != "pending" or r["status"] == 1)]
            if params.get("sortDirection") != "asc":
                found.reverse()
            return httpx.Response(200, json={"results": found})
        parts = path.strip("/").split("/")
        if parts[0] == "request":
            if not admin:
                return httpx.Response(403, json={"status": 403, "error": "no permission"})
            self.requests[int(parts[1]) - 1]["status"] = 2 if parts[2] == "approve" else 3
            return httpx.Response(200, json={})
        return httpx.Response(200, json=self._title(parts[0], int(parts[1])))
