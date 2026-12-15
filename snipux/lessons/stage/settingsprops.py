"""Settings' own rows, as `Prop`s: built from its kit, under its stylesheet.

`snipux.settings` is imported here only when a picture is wanted, because
Settings' Help page is what imports the lessons in the first place.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from snipux.i18n import tr

from .shot import Prop, shot

_WIDTH = 400
_PAD = 14


def replay_toggle(on: bool) -> Prop:
    from snipux.settings import kit

    row = kit.ToggleRow(
        tr("Instant replay"), tr("Keep the last few minutes, and save them after the fact."), on,
    )
    host = _host(kit.SectionHeading(tr("Instant replay")), kit.Card(row))
    return shot(host, {"replay": row.findChild(kit.Toggle)})


def words_field(typed: str, added: str = "") -> Prop:
    from snipux.settings import kit

    field = kit.TextField(typed, placeholder=tr("Add a word or phrase"))
    add = kit.Button(tr("Add"))
    line = QWidget()
    row = QHBoxLayout(line)
    row.setContentsMargins(_PAD, _PAD, _PAD, _PAD)
    row.addWidget(field, 1)
    row.addWidget(add)
    parts: list[QWidget] = [line]
    if added:
        parts.append(_padded(kit.Tag(added)))
    host = _host(kit.SectionHeading(tr("Words to hide")), kit.Card(*parts))
    return shot(host, {"words": field, "add": add})


def _host(*children: QWidget) -> QWidget:
    from snipux.settings import kit
    from snipux.settings.kit import palette

    host = QWidget()
    host.setObjectName("lessonHost")
    host.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    host.setStyleSheet(
        kit.stylesheet() + f"QWidget#lessonHost {{ background: {palette.BG_WINDOW}; }}"
    )
    host.setFixedWidth(_WIDTH)
    column = QVBoxLayout(host)
    column.setContentsMargins(_PAD, _PAD, _PAD, _PAD)
    column.setSpacing(10)
    for child in children:
        column.addWidget(child)
    return host


def _padded(widget: QWidget) -> QWidget:
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(_PAD, 0, _PAD, _PAD)
    row.addWidget(widget)
    row.addStretch()
    return holder
