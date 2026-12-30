"""Cards of Seerr for the poster views: titles, genres, studios and networks (no Qt: they are
made in worker threads)."""

from __future__ import annotations

from typing import Any

from jellyplayer.seerr import (
    SeerrClient,
    Title,
    asked_by,
    is_waiting,
    name_of,
    state_of,
    year_of,
)

Item = dict[str, Any]
ROW_SIZE = 20


def request_card(title: Title, *, who: bool = False, quick: bool = False) -> Item:
    """`who`: say who asked; `quick`: ✓ and ✕ on the poster."""
    request = title.get("request") or {}
    kind = "Série" if title["mediaType"] == "tv" else "Film"
    return {
        "Id": f"{title['mediaType']}/{title['id']}",
        "Type": "Request",
        "Name": name_of(title) or "Titre inconnu",
        "Subtitle": f"Par {asked_by(request)}" if who and request.get("requestedBy")
        else " · ".join(filter(None, (kind, year_of(title)))),
        "Poster": title.get("posterPath"),
        "State": state_of(title.get("mediaInfo")),
        "Quick": quick,
        "Seerr": title,
    }


def category_card(key: str, name: str, picture: str | None = None, *, logo: bool = False) -> Item:
    """What opens a category (CategoryPage); with a picture, a card of its own."""
    return {"Id": key, "Type": "Category", "Name": name, "Picture": picture, "Logo": logo}


def tile_cards(seerr: SeerrClient, key: str) -> list[Item]:
    return [category_card(t["key"], t["name"], t["picture"], logo=t["logo"])
            for t in seerr.tiles(key)]


def home_cards(seerr: SeerrClient) -> list[Item]:
    """The last requests: everybody's for those who decide, else one's own."""
    everybody = seerr.decides
    return [request_card(t, who=everybody, quick=everybody and is_waiting(t["request"]))
            for t in seerr.recent()]


def missing_cards(seerr: SeerrClient, term: str) -> list[Item]:
    """In the search of the library: what could be requested."""
    cards = [request_card(t) for t in seerr.search(term)]
    return [c for c in cards if (c["State"] or {}).get("key") != "available"][:ROW_SIZE]
