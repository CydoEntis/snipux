"""Two of the recents compared: what changed, boxed, and how it is shown."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from snipux.compare import WAYS, Way, picture_of_changes

from ...design import tokens
from ...i18n import tr
from ...winchrome import AccentButton, SecondaryButton, ui_font
from ..actions import Action
from ..combining.choices import Choices
from ..combining.preview import Preview
from ..entries import Entry
from ..metrics import VIEW_GAP, VIEW_MARGIN
from .comparing import Compared, Comparing

_WORKING = tr("Comparing…")


class ComparePage(QWidget):
    acted = Signal(object, QImage)      # Action.COPY or Action.EDIT
    left = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.way = Way.MARKED
        self.found: Compared | None = None
        self.made = QImage()
        self._comparing = Comparing(self)
        self._comparing.done.connect(self._on_done)
        self._preview = Preview()
        # Its row of buttons is wider than a narrow screen, which is what the
        # page it is in covers.
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(VIEW_GAP, VIEW_MARGIN, VIEW_GAP, VIEW_MARGIN)
        layout.setSpacing(VIEW_GAP)
        layout.addWidget(self._preview, 1)
        layout.addLayout(self._build_row())

    def _build_row(self) -> QHBoxLayout:
        self.said = QLabel()
        self.said.setFont(ui_font(13.0, 500))
        self.said.setStyleSheet(f"color: {tokens.Win.TEXT_PRIMARY}; background: transparent;")
        self.ways = Choices(tuple(way.value for way in WAYS))
        self.ways.chosen.connect(self._on_way)
        self.copy_button = AccentButton(tr("Copy"))
        self.copy_button.clicked.connect(self.copy)
        self.edit_button = SecondaryButton(tr("Edit"))
        self.edit_button.clicked.connect(self._on_edit)
        self.back_button = SecondaryButton(tr("Back"))
        self.back_button.clicked.connect(self.left)
        row = QHBoxLayout()
        row.setSpacing(VIEW_GAP)
        row.addStretch(1)
        for widget in (
            self.said, self.ways, self.copy_button, self.edit_button, self.back_button
        ):
            # The keys are the overlay's.
            widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            row.addWidget(widget)
        row.addStretch(1)
        return row

    def compare(self, entries: list[Entry]) -> None:
        """Two of them, the older first or not: which is which is when they
        were taken. Shown once they have been compared."""
        self.found, self.made = None, QImage()
        self._preview.show_picture(self.made)
        self.said.setText(_WORKING)
        self._can_act(False)
        self._comparing.start(entries)

    def stop(self) -> None:
        self._comparing.stop()

    def _on_done(self, found: Compared | None) -> None:
        if found is None:
            # One of them could not be read: gone since it was picked.
            self.left.emit()
            return
        self.found = found
        self.said.setText(found.differences.said())
        self._show()

    def _show(self) -> None:
        found = self.found
        self.made = picture_of_changes(found.older, found.newer, found.differences, self.way)
        self._preview.show_picture(self.made)
        self.ways.choose(self.way.value)
        self._can_act(True)

    def _can_act(self, can: bool) -> None:
        for widget in (self.ways, self.copy_button, self.edit_button):
            widget.setEnabled(can)

    def _on_way(self, way: str) -> None:
        self.way = Way(way)
        if self.found is not None:
            self._show()

    def copy(self) -> None:
        self._act(Action.COPY)

    def _on_edit(self) -> None:
        self._act(Action.EDIT)

    def _act(self, action: Action) -> None:
        # Ctrl+C reaches here while it is still comparing, too.
        if not self.made.isNull():
            self.acted.emit(action, self.made)
