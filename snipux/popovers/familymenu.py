"""The family menus: what a family slot's notch opens.

Every sibling in the family, the one the slot shows ticked. Shapes carry each
sibling's key, since the menu is for discovering a shape rather than for
reaching it; redaction rows carry what each one guarantees instead, because
blur on small text is famously recoverable and a user choosing between the
three needs to know.
"""

from __future__ import annotations

from PyQt6.QtCore import QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtWidgets import QVBoxLayout

from snipux import design
from snipux.toolbar import BarChrome

from .familyrow import _FamilyRow
from .surface import menu_geometry, paint_menu


class FamilyMenu(BarChrome):
    """A family slot's menu: every sibling, the one the slot shows ticked,
    and a pick that arms the sibling picked.

    A child of the window the bar sits over -- not of the bar, and not a
    top-level popup either, though the handoff draws one. Not the bar's,
    because a menu paints outside the bar's rect and above the strip that
    hangs under it. Not a popup, because a popup takes the keyboard while it
    is open, so a sibling's key and Esc would stop reaching the window, and
    a press outside a popup is replayed underneath or swallowed depending on
    the platform. As a child, the window's own press handler decides what a
    press outside the menu means -- close it, and nothing else -- and
    `BarChrome` keeps a press on the menu from ever reaching that handler.
    """

    siblingPicked = pyqtSignal(str)

    def __init__(self, family: str, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.family = family
        metric = design.tokens.BarMetric
        tokens = design.tokens
        if family == "shapes":
            width = metric.MENU_W_SHAPES
            entries = [(tool, tool, label, key, "") for tool, label, key in tokens.SHAPES]
        else:
            width = metric.MENU_W_REDACT
            entries = [
                (tool, glyph, label, "", note) for tool, glyph, label, note in tokens.REDACTIONS
            ]
        # Border-box, as the handoff insists: the width is the menu's whole
        # outside edge, padding and border included.
        self.setFixedWidth(width)
        inset = metric.MENU_PAD + metric.BORDER
        layout = QVBoxLayout(self)
        layout.setContentsMargins(inset, inset, inset, inset)
        layout.setSpacing(0)

        self._rows: dict[str, _FamilyRow] = {}
        for tool, glyph, label, key, note in entries:
            row = _FamilyRow(tool, glyph, label, key, note, width - 2 * inset, self)
            row.clicked.connect(lambda checked=False, t=tool: self._on_row_clicked(t))
            self._rows[tool] = row
            layout.addWidget(row)

        self._current = entries[0][0]
        self.set_current(self._current)
        self.resize(self.sizeHint())

    @property
    def current(self) -> str:
        return self._current

    def set_current(self, tool: str) -> None:
        """Tick `tool` without arming anything -- for seeding the menu with
        the sibling its slot shows before it opens.
        """
        self._current = tool
        for name, row in self._rows.items():
            row.set_selected(name == tool)

    def _on_row_clicked(self, tool: str) -> None:
        self.set_current(tool)
        self.hide()
        self.siblingPicked.emit(tool)

    def reposition(self, slot: QRect, bar: QRect, bounds: QRectF) -> None:
        """Centre over `slot` and open above `bar`, `MENU_OFFSET` clear of
        it -- below the bar instead when there is no room above inside
        `bounds`. All three are in the parent's coordinates.

        Above first, as the spec opens every menu: the bar sits below the
        selection whenever it can, so a menu opening downward would hang off
        the bottom of the monitor more often than not.
        """
        size = QSize(self.width(), self.sizeHint().height())
        self.setGeometry(menu_geometry(size, slot, bar, bounds))

    def paintEvent(self, event) -> None:
        paint_menu(self)
