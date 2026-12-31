"""The recents' cards, and the three ways they are laid out."""

from __future__ import annotations

from .drawing import answers, draws
from .recents import search_in

_CARD = "history.card.Card"
_GRID = "history.grid.view.Grid"
_LINE = "history.line.Line"
_STACK = "history.stack.Stack"

_WORDS = 600
# Not something done with it, as the others are: it is only made larger.
_LOOK = "Look"
# Cards past what is in view whose pictures are fetched already.
_AHEAD = 3


def cards(rail, mirror, near) -> dict:
    """What every view has. `near` says of a place whether its picture is
    wanted yet: there can be a hundred of them."""
    from ...history.actions import Action
    from ...history.pill import ICONS
    from ...i18n import tr

    return {
        "empty": "" if rail.cards else rail.empty,
        "actions": {
            action.value: {"label": action.label, "keys": action.keys, "icon": ICONS[action]}
            for action in Action
        } | {_LOOK: {"label": tr("Preview"), "keys": tr("Space"), "icon": "expand"}},
        **_said(),
        "cards": [card(each, mirror, near(place)) for place, each in enumerate(rail.cards)],
    }


def _said() -> dict:
    from ...i18n import tr

    return {"name": tr("Recents"), "unpin": tr("Unpin"), "pinned": tr("Pinned")}


def card(widget, mirror, is_near: bool) -> dict:
    from ...history.describing import age_of, kind_of
    from ...history.entries import taken_at, text_of

    entry, catalog = widget.entry, widget.context.catalog
    words = text_of(entry)
    return {
        "id": mirror.known(widget), "key": key_of(entry), "kind": kind_of(entry),
        "name": widget.accessibleName(), "title": catalog.title_of(entry),
        "age": age_of(taken_at(entry)), "duration": catalog.duration_of(entry),
        "pinned": catalog.is_pinned(entry), "on": widget.is_selected, "number": widget.number,
        "words": None if words is None else words[:_WORDS],
        "picture": _picture(widget, mirror) if is_near else mirror.pictures.sent(seen_as(entry)),
        "actions": _actions(widget),
    }


def key_of(entry) -> str:
    """The same each time the cards are made anew."""
    if hasattr(entry, "kind"):
        return f"{entry.kind} {entry.copied_at.isoformat()}"
    return str(entry)


def seen_as(entry) -> str:
    """A file edited since is another picture."""
    from ...history.entries import taken_at

    return f"{key_of(entry)} {taken_at(entry)}"


def _picture(widget, mirror) -> str | None:
    return mirror.pictures.add_for(
        seen_as(widget.entry), lambda: widget.context.thumbnails.of(widget.entry)
    )


def _actions(widget) -> list[str]:
    from ...history.actions import actions_for
    from ...history.pill import PILL_ACTIONS

    offered = actions_for(widget.entry, can_float=widget.context.can_float)
    return [_LOOK, *(action.value for action in PILL_ACTIONS if action in offered)]


@answers("press", _CARD)
def press(widget, _value) -> None:
    widget.clicked.emit()


@answers("pick", _CARD)
def pick(widget, _value) -> None:
    widget.picked.emit()


@answers("open", _CARD)
def look(widget, _value) -> None:
    widget.opened.emit()


@answers("drag", _CARD)
def drag(widget, _value) -> None:
    """Only Qt can hand a file to another program, so the page asks for it as
    the pointer pulls the card. Returns once it has been let go of."""
    widget.dragged.emit()


@answers("act", _CARD)
def act(widget, action: str) -> None:
    from ...history.actions import Action

    if action == _LOOK:
        widget.opened.emit()
    else:
        widget.acted.emit(Action(action))


@draws(_LINE)
def line(widget, mirror) -> dict:
    from ...history.card import card_height
    from ...history.linemetrics import metrics_for
    from ...history.metrics import CARD_BELOW_ROPE, PEG_ABOVE, PEG_DROP

    at, first = metrics_for(widget.size()), widget.first
    seen = range(first - _AHEAD, first + widget._in_view() + 1 + _AHEAD)
    return {
        **cards(widget, mirror, lambda place: place in seen), "kind": "recentsLine",
        "leaving": widget.is_leaving, "first": first, "falls": widget._falling.count > 0,
        "card": at.card, "tall": card_height(at.card), "gap": at.step - at.card, "lead": at.lead,
        "rope": at.top, "hang": PEG_DROP + CARD_BELOW_ROPE - PEG_ABOVE,
        "names": [widget.left_arrow.accessibleName(), widget.right_arrow.accessibleName()],
    }


@answers("first", _LINE)
def bring_first(widget, place: int) -> None:
    # The page has moved already: only where it came to is news.
    widget.scroll_to(place, glide=False)


@answers("left", _LINE)
def rolled_up(widget, _value) -> None:
    widget.left.emit()


@draws(_GRID)
def grid(widget, mirror) -> dict:
    from ...history.card import card_height
    from ...history.metrics import GRID_SIDE, GRID_TOP

    placed, room = widget.placed, widget.content.height()
    tall = card_height(placed.card_width)

    def near(place: int) -> bool:
        return -room < placed.cards[place].y() - widget.offset < 2 * room

    return {
        **cards(widget, mirror, near), "kind": "recentsGrid", "top": GRID_TOP, "side": GRID_SIDE,
        "card": placed.card_width, "tall": tall, "offset": widget.offset, "length": placed.height,
        "at": [[at.x(), at.y()] for at in placed.cards],
        "headings": [[top, said] for top, said in placed.headings],
        "filters": _filters(widget.chips), "filtered": widget.chips.filter,
    }


def _filters(chips) -> list[dict]:
    """A chip says its name and how many, two spaces apart."""
    said = {name: button.text().rsplit("  ", 1) for name, button in chips.buttons.items()}
    return [{"value": name, "label": label, "count": count} for name, (label, count) in said.items()]


@answers("filter", _GRID)
def filter_by(widget, name: str) -> None:
    widget.chips.buttons[name].click()


@answers("scroll", _GRID)
def scroll_grid(widget, offset: int) -> None:
    widget.scroll_by(offset - widget.offset)


@draws(_STACK)
def stack(widget, mirror) -> dict:
    from ...history.metrics import STACK_FOOT_H, STACK_HEAD_H, STACK_HINT, STACK_PAD
    from ...i18n import tr

    strip, room = widget.strip.geometry(), widget._window.height()
    tops = [each.y() + widget._offset for each in widget.cards]
    return {
        **cards(widget, mirror, lambda place: -room < tops[place] - widget._offset < 2 * room),
        "kind": "recentsStack", "heading": tr("Recents"), "hint": STACK_HINT,
        "strip": [strip.x(), strip.y(), strip.width(), strip.height()],
        "head": STACK_HEAD_H, "foot": STACK_FOOT_H, "side": STACK_PAD,
        "card": widget.cards[0].width() if widget.cards else 0,
        "tall": widget.cards[0].height() if widget.cards else 0,
        "offset": widget._offset, "length": widget._length() + widget.covered,
        "at": [[STACK_PAD, top] for top in tops], "search": search_in(widget, mirror),
        "onLeft": widget._on_left,
    }


@answers("scroll", _STACK)
def scroll_stack(widget, offset: int) -> None:
    widget.pull(offset - widget._offset)
