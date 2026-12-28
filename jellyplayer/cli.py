"""Command-line test tool.

    python -m jellyplayer.cli login [--server URL] [--user NAME]
    python -m jellyplayer.cli logout
    python -m jellyplayer.cli libs
    python -m jellyplayer.cli ls <parentId>
    python -m jellyplayer.cli search <titre>
    python -m jellyplayer.cli play <itemId|titre> [--source ID] [--fs] [--api-key]
                                  [--resume | --from-start]
"""

from __future__ import annotations

import argparse
import getpass
import logging
import sys
from collections.abc import Callable, Iterable
from typing import Any

from jellyplayer import api, config
from jellyplayer.api import JellyfinClient, JellyfinError
from jellyplayer.tracks import jellyfin_index

DEFAULT_SERVER = "http://jellyfin.local"


class CliError(Exception):
    pass


def fmt_time(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def print_table(rows: Iterable[Iterable[Any]]) -> None:
    rows = [[("" if c is None else str(c)) for c in r] for r in rows]
    if not rows:
        print("(vide)")
        return
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    for r in rows:
        print("  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip())


def client_from_config(cfg: config.Config) -> JellyfinClient:
    if not cfg.is_logged_in:
        raise CliError("Non connecté : lancez d'abord `login`.")
    return JellyfinClient(cfg.server_url, cfg.device_id, cfg.token, cfg.user_id)


# -- commands -----------------------------------------------------------------------


def cmd_login(args: argparse.Namespace, cfg: config.Config) -> None:
    server = args.server or input(f"Serveur [{cfg.server_url or DEFAULT_SERVER}] : ").strip()
    server = api.normalize_url(server or cfg.server_url or DEFAULT_SERVER)
    with JellyfinClient(server, cfg.device_id) as client:
        info = client.public_info()
        print(f"Serveur : {info.get('ServerName')} (Jellyfin {info.get('Version')})")
        user = args.user or input("Utilisateur : ").strip()
        password = getpass.getpass("Mot de passe : ")
        client.device_id = cfg.device_id_for(user)
        token, user_id = client.authenticate(user, password)
    cfg.signed_in(
        server_url=server, device_id=client.device_id, token=token, user_id=user_id, user_name=user
    )
    cfg.save()
    print(f"Connecté en tant que {user}. Configuration : {config.config_path()}")


def cmd_logout(_args: argparse.Namespace, cfg: config.Config) -> None:
    if cfg.is_logged_in:
        with client_from_config(cfg) as client:
            try:
                client.logout()
            except JellyfinError as e:
                print(f"Avertissement : {e}", file=sys.stderr)
    cfg.clear_auth()
    cfg.save()
    print("Déconnecté.")


def cmd_libs(_args: argparse.Namespace, cfg: config.Config) -> None:
    with client_from_config(cfg) as client:
        views = client.user_views()
    print_table(
        [["Id", "Nom", "Type"]]
        + [[v.get("Id"), v.get("Name"), v.get("CollectionType", "")] for v in views]
    )


def cmd_ls(args: argparse.Namespace, cfg: config.Config) -> None:
    with client_from_config(cfg) as client:
        result = client.items(
            args.parent_id, sort_by=["SortName"], sort_order="Ascending", fields=["MediaSources"]
        )
    rows: list[list[Any]] = [["Id", "Type", "Nom", "Année", "État"]]
    for it in result.get("Items", []):
        ud = it.get("UserData") or {}
        pos = api.ticks_to_seconds(ud.get("PlaybackPositionTicks"))
        state = "vu" if ud.get("Played") else (f"à {fmt_time(pos)}" if pos > 0 else "")
        rows.append(
            [it.get("Id"), it.get("Type"), it.get("Name"), it.get("ProductionYear", ""), state]
        )
    print_table(rows)
    print(f"{result.get('TotalRecordCount', len(rows) - 1)} élément(s)")


PLAYABLE_TYPES = ["Movie", "Episode", "Video", "MusicVideo"]


def is_item_id(value: str) -> bool:
    v = value.replace("-", "")
    return len(v) == 32 and all(c in "0123456789abcdefABCDEF" for c in v)


def search_playable(client: JellyfinClient, term: str, limit: int = 20) -> list[dict[str, Any]]:
    result = client.items(
        recursive=True,
        include_item_types=PLAYABLE_TYPES,
        search_term=term,
        sort_by=["SortName"],
        limit=limit,
    )
    return result.get("Items", [])


def item_label(it: dict[str, Any]) -> str:
    if it.get("Type") == "Episode":
        return (
            f"{it.get('SeriesName', '')} S{it.get('ParentIndexNumber') or 0:02d}"
            f"E{it.get('IndexNumber') or 0:02d} - {it.get('Name')}"
        )
    return f"{it.get('Name')} ({it.get('ProductionYear', '?')})"


def print_items(items: list[dict[str, Any]]) -> None:
    rows = [[i["Id"], i.get("Type"), item_label(i)] for i in items]
    print_table([["Id", "Type", "Titre"], *rows] if rows else [])


def resolve_item_id(client: JellyfinClient, value: str) -> str:
    """Accept an item id, or a title to search among playable items."""
    if is_item_id(value):
        return value
    found = search_playable(client, value)
    exact = [i for i in found if (i.get("Name") or "").casefold() == value.casefold()]
    if len(exact) == 1:
        found = exact
    if not found:
        raise CliError(f"Aucun film ou épisode ne correspond à « {value} ».")
    if len(found) > 1:
        print_items(found)
        raise CliError("Plusieurs résultats : relancez `play` avec l'Id voulu.")
    print(f"Trouvé : {item_label(found[0])}")
    return found[0]["Id"]


def cmd_search(args: argparse.Namespace, cfg: config.Config) -> None:
    with client_from_config(cfg) as client:
        print_items(search_playable(client, args.term, limit=50))


def describe_source(src: dict[str, Any]) -> None:
    size = src.get("Size") or 0
    print(
        f"Source {src.get('Id')} : {src.get('Container')}, "
        f"{size / 1024**3:.2f} Gio, {(src.get('Bitrate') or 0) / 1e6:.1f} Mb/s"
    )
    for s in src.get("MediaStreams") or []:
        if s.get("Type") not in ("Video", "Audio", "Subtitle"):
            continue
        flags = [f for f, k in (("défaut", "IsDefault"), ("forcé", "IsForced")) if s.get(k)]
        if s.get("IsExternal"):
            flags.append("externe")
        print(
            f"  #{s.get('Index'):>2} {s.get('Type'):<8} {s.get('Codec', ''):<8} "
            f"{s.get('Language') or '-':<4} {s.get('DisplayTitle', '')}"
            + (f" [{', '.join(flags)}]" if flags else "")
        )


def print_mpv_tracks(tracks: list[dict[str, Any]], streams: list[dict[str, Any]]) -> None:
    print("Pistes vues par mpv (→ index Jellyfin) :")
    for t in tracks:
        sel = "*" if t.get("selected") else " "
        jf = jellyfin_index(streams, tracks, t)
        print(
            f" {sel} {t.get('type'):<5} id={t.get('id')} ff-index={t.get('ff-index')} "
            f"→ #{'-' if jf is None else jf}  "
            f"lang={t.get('lang') or '-'} codec={t.get('codec')} {t.get('title') or ''}"
        )


def resume_position(item: dict[str, Any]) -> float:
    ud = item.get("UserData") or {}
    return api.ticks_to_seconds(ud.get("PlaybackPositionTicks"))


def choose_start(item: dict[str, Any], args: argparse.Namespace) -> float:
    """Offer « Reprendre à hh:mm:ss » / « Depuis le début » when a position is saved."""
    pos = resume_position(item)
    if pos <= 0 or args.from_start:
        return 0.0
    if args.resume:
        return pos
    while True:
        answer = input(
            f"Reprendre à {fmt_time(pos)} [R] ou depuis le début [d] ? "
        ).strip().lower()
        if answer in ("", "r", "reprendre"):
            return pos
        if answer in ("d", "debut", "début"):
            return 0.0


def cmd_play(args: argparse.Namespace, cfg: config.Config) -> None:
    from jellyplayer import player  # loads libmpv only when needed

    with client_from_config(cfg) as client:
        args.item_id = resolve_item_id(client, args.item_id)
        item = client.item(args.item_id)
        info = client.playback_info(args.item_id)
        src = info.source(args.source)
        source_id = src["Id"]
        print(f"{item.get('Name')} ({item.get('ProductionYear', '?')})")
        describe_source(src)
        start = choose_start(item, args)

        url = client.stream_url(args.item_id, source_id, api_key=args.api_key)
        headers = [] if args.api_key else [client.mpv_auth_header()]
        streams = src.get("MediaStreams") or []
        reporter = player.Reporter(client, args.item_id, source_id, info.play_session_id, streams)

        def on_event(event: player.Event, state: player.PlaybackState) -> None:
            if event is player.Event.LOADED:
                print_mpv_tracks(state.tracks, streams)
            reporter(event, state)
            if event is player.Event.LOADED and reporter.started:
                print("Lecture signalée au serveur (Direct Play).")

        state = player.PlaybackState(position=start)
        try:
            state = player.play(
                url,
                headers,
                title=item.get("Name"),
                start=start,
                fullscreen=args.fs,
                on_event=on_event,
            )
        finally:
            reporter.stop(reporter.last_state or state)
        if state.error:
            raise CliError(f"Lecture impossible ({state.error}).")
        print(f"Arrêt à {fmt_time(state.position)}" + (" (fin)" if state.reached_end else ""))


# -- entry point --------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jellyplayer.cli", description="JellyPlayer CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("login", help="se connecter au serveur")
    p.add_argument("--server")
    p.add_argument("--user")
    p.set_defaults(func=cmd_login)

    sub.add_parser("logout", help="se déconnecter").set_defaults(func=cmd_logout)
    sub.add_parser("libs", help="lister les bibliothèques").set_defaults(func=cmd_libs)

    p = sub.add_parser("ls", help="lister le contenu d'un dossier/bibliothèque")
    p.add_argument("parent_id")
    p.set_defaults(func=cmd_ls)

    p = sub.add_parser("search", help="chercher un film ou un épisode par titre")
    p.add_argument("term")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("play", help="lire un élément en Direct Play (Id ou titre)")
    p.add_argument("item_id", metavar="id_ou_titre")
    p.add_argument("--source", help="MediaSourceId (défaut : la première)")
    p.add_argument("--fs", action="store_true", help="plein écran")
    p.add_argument("--api-key", action="store_true", help="repli : ApiKey dans l'URL")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--resume", action="store_true", help="reprendre sans demander")
    group.add_argument("--from-start", action="store_true", help="depuis le début sans demander")
    p.set_defaults(func=cmd_play)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure: Callable[..., None] | None = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.WARNING, format="Avertissement : %(message)s")
    args = build_parser().parse_args(argv)
    cfg = config.load()
    try:
        args.func(args, cfg)
    except api.AuthError as e:
        print(f"Erreur d'authentification : {e}. Reconnectez-vous avec `login`.", file=sys.stderr)
        return 2
    except api.NotFoundError as e:
        print(f"Introuvable : {e}", file=sys.stderr)
        return 3
    except (JellyfinError, CliError, RuntimeError) as e:
        print(f"Erreur : {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
