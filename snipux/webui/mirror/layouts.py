"""Rows, columns, grids and lines that wrap."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QBoxLayout, QGridLayout, QLayout, QStackedLayout

if TYPE_CHECKING:
    from .walking import Mirror

_ROWS = (QBoxLayout.Direction.LeftToRight, QBoxLayout.Direction.RightToLeft)


def laid_out(layout: QLayout, mirror: Mirror) -> dict:
    """`layout` as a node: what is in it, in order, as far apart as it was."""
    if isinstance(layout, QStackedLayout):
        return {"kind": "stack", "children": mirror.nodes([layout.currentWidget()])}
    margins = layout.contentsMargins()
    node = {
        "pad": [margins.top(), margins.right(), margins.bottom(), margins.left()],
        "gap": max(0, layout.spacing()),
    }
    if isinstance(layout, QGridLayout):
        return {
            **node, "kind": "grid", "columns": _columns(layout), "children": _cells(layout, mirror),
        }
    if isinstance(layout, QBoxLayout):
        kind = "row" if layout.direction() in _ROWS else "column"
        return {**node, "kind": kind, "children": _boxed(layout, mirror)}
    return {**node, "kind": "wrap", "children": _items(layout, mirror)}


def _boxed(layout: QBoxLayout, mirror: Mirror) -> list[dict]:
    children = []
    for index in range(layout.count()):
        item = layout.itemAt(index)
        node = _item(item, mirror)
        if node is None:
            continue
        if layout.stretch(index):
            node["grow"] = layout.stretch(index)
        align = _alignment(item.alignment())
        if align:
            node["align"] = align
        children.append(node)
    return children


def _items(layout: QLayout, mirror: Mirror) -> list[dict]:
    nodes = (_item(layout.itemAt(index), mirror) for index in range(layout.count()))
    return [node for node in nodes if node is not None]


def _cells(layout: QGridLayout, mirror: Mirror) -> list[dict]:
    cells = []
    for index in range(layout.count()):
        node = _item(layout.itemAt(index), mirror)
        if node is not None:
            cells.append({**node, "cell": list(layout.getItemPosition(index))})
    return cells


def _columns(layout: QGridLayout) -> list[list[int]]:
    """How wide each is at least, and its share of the rest."""
    return [
        [layout.columnMinimumWidth(column), layout.columnStretch(column)]
        for column in range(layout.columnCount())
    ]


def _item(item, mirror: Mirror) -> dict | None:
    if item.widget() is not None:
        return mirror.node(item.widget())
    if item.layout() is not None:
        inner = laid_out(item.layout(), mirror)
        return inner if inner["children"] else None
    spacer = item.spacerItem()
    if spacer is None:
        return None
    if spacer.expandingDirections():
        return {"kind": "space", "grow": 1}
    return {"kind": "space", "size": max(spacer.sizeHint().width(), spacer.sizeHint().height())}


def _alignment(alignment: Qt.AlignmentFlag) -> str:
    flags = Qt.AlignmentFlag
    if alignment & (flags.AlignRight | flags.AlignBottom):
        return "end"
    if alignment & (flags.AlignHCenter | flags.AlignVCenter):
        return "center"
    return "start" if alignment & (flags.AlignLeft | flags.AlignTop) else ""
