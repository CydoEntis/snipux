"""The picked ones as one picture, and how they are put together."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from snipux.combo import BETWEENS, Between, Combo, join

from ...i18n import tr
from ...winchrome import AccentButton, SecondaryButton
from ..actions import Action
from ..entries import Entry, picture_of
from ..metrics import VIEW_GAP, VIEW_MARGIN
from .choices import Choices
from .preview import Preview

_BY, _STACKED = "Side by side", "Stacked"


def _labels() -> dict[str, str]:
    """What each choice's button says, by the name it is chosen by."""
    return {
        _BY: tr("Side by side"),
        _STACKED: tr("Stacked"),
        Between.NOTHING.value: tr("Plain"),
        Between.ARROWS.value: tr("Arrows"),
        Between.NAMES.value: tr("Names"),
    }


class CombinePage(QWidget):
    acted = Signal(object, QImage)      # Action.COPY or Action.EDIT
    left = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._pictures: list[QImage] = []
        self.combo = Combo()
        self.joined = QImage()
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
        self.ways = Choices((_BY, _STACKED), _labels())
        self.ways.chosen.connect(self._on_way)
        self.betweens = Choices(tuple(each.value for each in BETWEENS), _labels())
        self.betweens.chosen.connect(self._on_between)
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
            self.ways, self.betweens, self.copy_button, self.edit_button, self.back_button
        ):
            # The keys are the overlay's.
            widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            row.addWidget(widget)
        row.addStretch(1)
        return row

    def show_joined(self, entries: list[Entry]) -> bool:
        """Whether there are two of them still to be read."""
        pictures = [picture_of(entry) for entry in entries]
        self._pictures = [picture for picture in pictures if picture is not None]
        # Two of them are nearly always a thing and what became of it.
        names = tr("Before / after") if len(self._pictures) == 2 else tr("Numbers")
        self.betweens.rename(Between.NAMES.value, names)
        if len(self._pictures) < 2:
            return False
        self._join()
        return True

    def _join(self) -> None:
        self.joined = join(self._pictures, self.combo)
        self._preview.show_picture(self.joined)
        self.ways.choose(_STACKED if self.combo.stacked else _BY)
        self.betweens.choose(self.combo.between.value)

    def _on_way(self, way: str) -> None:
        self.combo = replace(self.combo, stacked=way == _STACKED)
        self._join()

    def _on_between(self, between: str) -> None:
        self.combo = replace(self.combo, between=Between(between))
        self._join()

    def copy(self) -> None:
        self.acted.emit(Action.COPY, self.joined)

    def _on_edit(self) -> None:
        self.acted.emit(Action.EDIT, self.joined)
