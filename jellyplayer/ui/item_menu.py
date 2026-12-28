"""Right-click menu of a card: play, open, my list, seen, forget the position."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtWidgets import QMenu, QWidget

from jellyplayer.ui.labels import PLAYABLE_TYPES, is_favorite, is_played, resume_seconds

Item = dict[str, Any]


def build_item_menu(
    parent: QWidget,
    session: Any,
    item: Item,
    *,
    play: Callable[[Item], None],
    open_item: Callable[[Item], None],
    on_error: Callable[[Exception], None],
) -> QMenu | None:
    """None for the cards that have no user data of their own (people, folders…)."""
    kind = item.get("Type")
    if kind not in PLAYABLE_TYPES and kind != "Series":
        return None
    client, item_id = session.client, item["Id"]
    menu = QMenu(parent)

    def call(fn: Callable[[], Any]) -> None:
        session.run(fn, lambda _r: session.item_changed.emit(item_id), on_error, owner=session)

    def add(text: str, slot: Callable[[], None]) -> None:
        menu.addAction(text).triggered.connect(lambda _c=False: slot())

    resumable = resume_seconds(item) > 0
    add("Reprendre" if resumable and not is_played(item) else "Lire", lambda: play(item))
    add("Voir la fiche", lambda: open_item(item))
    menu.addSeparator()
    fav, seen = is_favorite(item), is_played(item)
    add("Retirer de ma liste" if fav else "Ajouter à ma liste",
        lambda: call(lambda: client.set_favorite(item_id, not fav)))
    add("Marquer comme non vu" if seen else "Marquer comme vu",
        lambda: call(lambda: client.set_played(item_id, not seen)))
    if resumable:
        add("Oublier la position de lecture", lambda: call(lambda: client.clear_resume(item_id)))
    return menu
