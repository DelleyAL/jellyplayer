"""Jellyfin HTTP client (no Qt dependency).

Every endpoint, parameter and schema used here was checked against the server's
docs/openapi.json (Jellyfin 12.4.0). Authentication uses only the
`Authorization: MediaBrowser ...` header: no legacy header, no api_key query parameter.
"""

from __future__ import annotations

import json
import logging
import socket
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit

import httpx

from jellyplayer import __version__

CLIENT_NAME = "JellyPlayer"
TICKS_PER_SECOND = 10_000_000
DEFAULT_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
CONNECT_RETRY_DELAYS: tuple[float, ...] = (0.5, 1.5)
TRACKS_KEY = "tracks"  # in the display preferences of a series
SUBTITLE_FORMATS = {"subrip": "srt", "srt": "srt", "ass": "ass", "ssa": "ssa", "webvtt": "vtt"}

log = logging.getLogger(__name__)


class JellyfinError(Exception):
    """Any failure talking to the server."""


class AuthError(JellyfinError):
    """401/403: bad credentials or expired token."""


class NotFoundError(JellyfinError):
    """404: unknown item or endpoint."""


def ticks_to_seconds(ticks: int | None) -> float:
    return (ticks or 0) / TICKS_PER_SECOND


def seconds_to_ticks(seconds: float | None) -> int:
    return int(round((seconds or 0.0) * TICKS_PER_SECOND))


def _quote(value: str) -> str:
    """Make a value safe inside a double-quoted MediaBrowser header field."""
    return value.replace("\\", "").replace('"', "").replace(",", " ")


def _read_tracks(prefs: dict[str, Any]) -> dict[str, Any]:
    try:
        kept = json.loads((prefs.get("CustomPrefs") or {}).get(TRACKS_KEY) or "{}")
    except ValueError:
        return {}
    if not isinstance(kept, dict):
        return {}
    out = {"audio": kept["audio"]} if isinstance(kept.get("audio"), dict) else {}
    if "subtitle" in kept and isinstance(kept["subtitle"], dict | None):
        out["subtitle"] = kept["subtitle"]
    return out


@dataclass
class PlaybackInfo:
    play_session_id: str
    media_sources: list[dict[str, Any]] = field(default_factory=list)

    def source(self, media_source_id: str | None = None) -> dict[str, Any]:
        if not self.media_sources:
            raise JellyfinError("Aucune source média pour cet élément")
        if media_source_id is None:
            return self.media_sources[0]
        for src in self.media_sources:
            if src.get("Id") == media_source_id:
                return src
        raise NotFoundError(f"Source média introuvable : {media_source_id}")


class JellyfinClient:
    def __init__(
        self,
        base_url: str,
        device_id: str,
        token: str | None = None,
        user_id: str | None = None,
        *,
        device_name: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = normalize_url(base_url)
        self.device_id = device_id
        self.device_name = device_name or socket.gethostname()
        self.token = token or None
        self.user_id = user_id or None
        self._http = httpx.Client(
            base_url=self.base_url, timeout=DEFAULT_TIMEOUT, transport=transport
        )

    # -- plumbing ---------------------------------------------------------------

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> JellyfinClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def auth_header(self) -> str:
        parts = [
            f'Client="{CLIENT_NAME}"',
            f'Device="{_quote(self.device_name)}"',
            f'DeviceId="{_quote(self.device_id)}"',
            f'Version="{__version__}"',
        ]
        if self.token:
            parts.append(f'Token="{_quote(self.token)}"')
        return "MediaBrowser " + ", ".join(parts)

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
        timeout: float | None = None,
    ) -> httpx.Response:
        clean = {k: v for k, v in (params or {}).items() if v is not None}
        try:
            for attempt, delay in enumerate((*CONNECT_RETRY_DELAYS, None)):
                try:
                    resp = self._http.request(
                        method,
                        path,
                        # httpx drops a query string already in `path` when params is given.
                        params=clean or None,
                        json=json,
                        headers={"Authorization": self.auth_header()},
                        **({"timeout": httpx.Timeout(timeout, connect=5.0)} if timeout else {}),
                    )
                    break
                except httpx.ConnectError:
                    # Nothing was sent (DNS failure, refused connection): safe to retry,
                    # even for POST. Covers intermittent name resolution failures.
                    if delay is None:
                        raise
                    log.debug("Connexion impossible (essai %d), nouvel essai", attempt + 1)
                    time.sleep(delay)
        except httpx.TimeoutException as e:
            raise JellyfinError(f"Délai dépassé en contactant {self.base_url}") from e
        except httpx.HTTPError as e:
            raise JellyfinError(f"Serveur injoignable ({self.base_url}) : {e}") from e
        log.debug("%s %s -> %s", method, path, resp.status_code)
        if resp.status_code in (401, 403):
            raise AuthError(f"Accès refusé ({resp.status_code}) sur {path}")
        if resp.status_code == 404:
            raise NotFoundError(f"Introuvable (404) : {path}")
        if resp.is_error:
            raise JellyfinError(f"Erreur serveur {resp.status_code} sur {path}")
        return resp

    def _require_user(self) -> str:
        if not self.user_id:
            raise AuthError("Non connecté")
        return self.user_id

    # -- system / auth ----------------------------------------------------------

    def public_info(self) -> dict[str, Any]:
        return self._request("GET", "/System/Info/Public").json()

    def authenticate(self, username: str, password: str) -> tuple[str, str]:
        """POST /Users/AuthenticateByName; returns (access_token, user_id)."""
        data = self._request(
            "POST", "/Users/AuthenticateByName", json={"Username": username, "Pw": password}
        ).json()
        token = data.get("AccessToken")
        user_id = (data.get("User") or {}).get("Id")
        if not token or not user_id:
            raise JellyfinError("Réponse d'authentification inattendue")
        self.token, self.user_id = token, user_id
        return token, user_id

    def me(self) -> dict[str, Any]:
        """The account signed in: name, picture, rights."""
        return self._request("GET", "/Users/Me").json()

    def approve_code(self, code: str) -> None:
        """Lets the device or service showing `code` in as this person (Quick Connect)."""
        self._request("POST", "/QuickConnect/Authorize",
                      params={"code": code, "userId": self._require_user()})

    def logout(self) -> None:
        self._request("POST", "/Sessions/Logout")
        self.token = None

    # -- browsing -----------------------------------------------------------------

    def user_views(self) -> list[dict[str, Any]]:
        data = self._request("GET", "/UserViews", params={"userId": self._require_user()})
        return data.json().get("Items", [])

    def items(
        self,
        parent_id: str | None = None,
        *,
        recursive: bool | None = None,
        include_item_types: list[str] | None = None,
        sort_by: list[str] | None = None,
        sort_order: str | None = None,
        fields: list[str] | None = None,
        search_term: str | None = None,
        start_index: int | None = None,
        limit: int | None = None,
        genres: list[str] | None = None,
        filters: list[str] | None = None,
        image_types: list[str] | None = None,
        person_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """GET /Items; returns the BaseItemDtoQueryResult (Items, TotalRecordCount).

        `genres` are names (pipe-separated in the query, they may contain commas);
        `filters`: IsPlayed, IsUnplayed, IsResumable…; `image_types`: items that have
        all of these images (Backdrop, Logo…)."""
        params: dict[str, Any] = {
            "userId": self._require_user(),
            "parentId": parent_id,
            "recursive": None if recursive is None else str(recursive).lower(),
            "includeItemTypes": ",".join(include_item_types) if include_item_types else None,
            "sortBy": ",".join(sort_by) if sort_by else None,
            "sortOrder": sort_order,
            "fields": ",".join(fields) if fields else None,
            "searchTerm": search_term,
            "startIndex": start_index,
            "limit": limit,
            "genres": "|".join(genres) if genres else None,
            "filters": ",".join(filters) if filters else None,
            "imageTypes": ",".join(image_types) if image_types else None,
            "personIds": ",".join(person_ids) if person_ids else None,
        }
        return self._request("GET", "/Items", params=params).json()

    def similar(self, item_id: str, limit: int = 16) -> list[dict[str, Any]]:
        """GET /Items/{id}/Similar: « Vous pourriez aussi aimer »."""
        data = self._request(
            "GET",
            f"/Items/{item_id}/Similar",
            params={"userId": self._require_user(), "limit": limit},
        ).json()
        return data.get("Items", [])

    def item(self, item_id: str) -> dict[str, Any]:
        return self._request(
            "GET", f"/Items/{item_id}", params={"userId": self._require_user()}
        ).json()

    def resume_items(self, limit: int = 24) -> list[dict[str, Any]]:
        """GET /UserItems/Resume: partially watched videos."""
        data = self._request(
            "GET",
            "/UserItems/Resume",
            params={"userId": self._require_user(), "limit": limit, "mediaTypes": "Video"},
        ).json()
        return data.get("Items", [])

    def next_up(self, limit: int = 24, series_id: str | None = None) -> list[dict[str, Any]]:
        """GET /Shows/NextUp: next episode to watch for each series."""
        data = self._request(
            "GET",
            "/Shows/NextUp",
            params={"userId": self._require_user(), "limit": limit, "seriesId": series_id},
        ).json()
        return data.get("Items", [])

    def latest(self, parent_id: str, limit: int = 24) -> list[dict[str, Any]]:
        """GET /Items/Latest (returns a plain array; episodes grouped by series)."""
        return self._request(
            "GET",
            "/Items/Latest",
            params={"userId": self._require_user(), "parentId": parent_id, "limit": limit},
        ).json()

    def seasons(self, series_id: str) -> list[dict[str, Any]]:
        data = self._request(
            "GET", f"/Shows/{series_id}/Seasons", params={"userId": self._require_user()}
        ).json()
        return data.get("Items", [])

    def episodes(self, series_id: str, season_id: str | None = None) -> list[dict[str, Any]]:
        data = self._request(
            "GET",
            f"/Shows/{series_id}/Episodes",
            params={
                "userId": self._require_user(),
                "seasonId": season_id,
                "fields": "Overview",
            },
        ).json()
        return data.get("Items", [])

    def media_segments(
        self, item_id: str, types: list[str] | None = None
    ) -> list[dict[str, Any]]:
        """GET /MediaSegments/{itemId}: intro, outro… (empty without a detection plugin)."""
        params = {"includeSegmentTypes": types} if types else None
        data = self._request("GET", f"/MediaSegments/{item_id}", params=params).json()
        return data.get("Items", [])

    def set_played(self, item_id: str, played: bool) -> dict[str, Any]:
        """POST (played) / DELETE (unplayed) /UserPlayedItems/{id}; returns UserItemDataDto."""
        resp = self._request(
            "POST" if played else "DELETE",
            f"/UserPlayedItems/{item_id}",
            params={"userId": self._require_user()},
        )
        return resp.json() if resp.content else {}

    def set_favorite(self, item_id: str, favorite: bool) -> dict[str, Any]:
        """POST / DELETE /UserFavoriteItems/{id} (« Ma liste »); returns UserItemDataDto."""
        resp = self._request(
            "POST" if favorite else "DELETE",
            f"/UserFavoriteItems/{item_id}",
            params={"userId": self._require_user()},
        )
        return resp.json() if resp.content else {}

    def clear_resume(self, item_id: str) -> None:
        """Forget the playback position; the other user data are left alone."""
        self._request(
            "POST",
            f"/UserItems/{item_id}/UserData",
            params={"userId": self._require_user()},
            json={"PlaybackPositionTicks": 0},
        )

    def image_url(
        self,
        item_id: str,
        image_type: str = "Primary",
        *,
        tag: str | None = None,
        max_height: int | None = None,
        max_width: int | None = None,
    ) -> str:
        params: dict[str, Any] = {"quality": 90}
        if tag:
            params["tag"] = tag
        if max_height:
            params["maxHeight"] = max_height
        if max_width:
            params["maxWidth"] = max_width
        return f"{self.base_url}/Items/{item_id}/Images/{image_type}?{urlencode(params)}"

    def user_image_url(self, user_id: str, tag: str) -> str:
        return f"{self.base_url}/UserImage?{urlencode({'userId': user_id, 'tag': tag})}"

    def get_bytes(self, url: str) -> bytes:
        """Download an absolute URL on this server (images)."""
        if not url.startswith(self.base_url + "/"):
            raise JellyfinError("URL hors du serveur")
        parts = urlsplit(url)
        params = dict(parse_qsl(parts.query))
        return self._request("GET", parts.path, params=params).content

    def subtitle_url(self, item_id: str, media_source_id: str, stream: dict[str, Any]) -> str:
        """Delivery URL of a subtitle stream (used for external subtitles with sub-add)."""
        codec = (stream.get("Codec") or "srt").lower()
        fmt = SUBTITLE_FORMATS.get(codec, codec)
        return (
            f"{self.base_url}/Videos/{item_id}/{media_source_id}/Subtitles/"
            f"{stream['Index']}/Stream.{fmt}"
        )

    def subtitle(
        self, item_id: str, media_source_id: str, stream: dict[str, Any], timeout: float = 600.0
    ) -> bytes:
        """Download a subtitle stream. For an embedded one, the server first extracts it
        (once: it reads the whole file, which can take minutes), hence the long timeout."""
        path = urlsplit(self.subtitle_url(item_id, media_source_id, stream)).path
        return self._request("GET", path, timeout=timeout).content

    # -- tracks chosen by hand, kept per series ----------------------------------------
    # In the user's own space on the server (one per item and per app), so that every device
    # follows. Same format as web/js/api.js.

    def _series_prefs(self, method: str, series_id: str, body: Any = None) -> httpx.Response:
        params = {"userId": self._require_user(), "client": CLIENT_NAME}
        return self._request(
            method, f"/DisplayPreferences/{series_id}", params=params, json=body, timeout=5
        )

    def series_tracks(self, series_id: str) -> dict[str, Any]:
        """{"audio": track, "subtitle": track or None}, with only what was chosen by hand."""
        return _read_tracks(self._series_prefs("GET", series_id).json())

    def keep_series_tracks(self, series_id: str, changes: dict[str, Any]) -> None:
        prefs = self._series_prefs("GET", series_id).json()
        custom = dict(prefs.get("CustomPrefs") or {})
        custom[TRACKS_KEY] = json.dumps({**_read_tracks(prefs), **changes})
        self._series_prefs("POST", series_id, {**prefs, "CustomPrefs": custom})

    # -- playback -----------------------------------------------------------------

    def playback_info(self, item_id: str) -> PlaybackInfo:
        """GET /Items/{id}/PlaybackInfo: only used for MediaSources and PlaySessionId."""
        data = self._request(
            "GET", f"/Items/{item_id}/PlaybackInfo", params={"userId": self._require_user()}
        ).json()
        return PlaybackInfo(
            play_session_id=data.get("PlaySessionId") or "",
            media_sources=data.get("MediaSources") or [],
        )

    def stream_url(self, item_id: str, media_source_id: str, *, api_key: bool = False) -> str:
        """Static stream of the original file (never transcoded).

        `api_key=True` is the fallback for when header auth is refused: adds `ApiKey=`.
        """
        params: dict[str, str] = {"static": "true", "mediaSourceId": media_source_id}
        if api_key and self.token:
            params["ApiKey"] = self.token
        return f"{self.base_url}/Videos/{item_id}/stream?{urlencode(params)}"

    def mpv_auth_header(self) -> str:
        """Minimal header for mpv's comma-separated `http-header-fields` (no comma inside)."""
        if not self.token:
            raise AuthError("Non connecté")
        return f'Authorization: MediaBrowser Token="{_quote(self.token)}"'

    @staticmethod
    def _playing_body(
        item_id: str,
        media_source_id: str,
        play_session_id: str,
        position_ticks: int,
        is_paused: bool,
        audio_stream_index: int | None,
        subtitle_stream_index: int | None,
    ) -> dict[str, Any]:
        """Shared body of PlaybackStartInfo / PlaybackProgressInfo.

        SubtitleStreamIndex is -1 when no subtitle is shown (Jellyfin's convention).
        """
        body: dict[str, Any] = {
            "ItemId": item_id,
            "MediaSourceId": media_source_id,
            "PlaySessionId": play_session_id,
            "PlayMethod": "DirectPlay",
            "CanSeek": True,
            "IsPaused": is_paused,
            "PositionTicks": position_ticks,
            "SubtitleStreamIndex": -1 if subtitle_stream_index is None else subtitle_stream_index,
        }
        if audio_stream_index is not None:
            body["AudioStreamIndex"] = audio_stream_index
        return body

    def report_start(
        self,
        item_id: str,
        media_source_id: str,
        play_session_id: str,
        *,
        position_ticks: int = 0,
        is_paused: bool = False,
        audio_stream_index: int | None = None,
        subtitle_stream_index: int | None = None,
    ) -> None:
        """POST /Sessions/Playing (PlaybackStartInfo)."""
        body = self._playing_body(
            item_id, media_source_id, play_session_id, position_ticks, is_paused,
            audio_stream_index, subtitle_stream_index,
        )
        self._request("POST", "/Sessions/Playing", json=body)

    def report_progress(
        self,
        item_id: str,
        media_source_id: str,
        play_session_id: str,
        *,
        position_ticks: int,
        is_paused: bool,
        audio_stream_index: int | None = None,
        subtitle_stream_index: int | None = None,
    ) -> None:
        """POST /Sessions/Playing/Progress (PlaybackProgressInfo)."""
        body = self._playing_body(
            item_id, media_source_id, play_session_id, position_ticks, is_paused,
            audio_stream_index, subtitle_stream_index,
        )
        self._request("POST", "/Sessions/Playing/Progress", json=body)

    def report_stopped(
        self, item_id: str, media_source_id: str, play_session_id: str, *, position_ticks: int
    ) -> None:
        """POST /Sessions/Playing/Stopped (PlaybackStopInfo)."""
        self._request(
            "POST",
            "/Sessions/Playing/Stopped",
            json={
                "ItemId": item_id,
                "MediaSourceId": media_source_id,
                "PlaySessionId": play_session_id,
                "PositionTicks": position_ticks,
            },
        )


def normalize_url(url: str) -> str:
    url = url.strip().rstrip("/")
    if url and "://" not in url:
        url = "http://" + url
    return url
