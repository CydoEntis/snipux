"""The footer's two lines: how the edit stands, and where the file is."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PyQt6.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetrics
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ... import design, output
from ...design import tokens
from ...winchrome import _mono_font, _ui_font

_C = tokens.PlayerColor

_ICON = 14
_ICON_GAP = 7
# How long something said in passing stays up.
_REPORT_MS = 4000


class FooterStatus(QWidget):
    # What was said in passing has been up long enough.
    expired = pyqtSignal()

    def __init__(self, room: Callable[[], int]):
        """`room` is how wide the footer has room for the two lines to be."""
        super().__init__()
        self._room = room
        self._path: Path | None = None
        self.setStyleSheet("background: transparent;")
        stack = QVBoxLayout(self)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(5)
        stack.addStretch()
        stack.addLayout(self._build_state_row())
        stack.addWidget(self._build_path())
        stack.addStretch()

    def _build_state_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(_ICON_GAP)
        self._icon = QLabel()
        self._icon.setFixedSize(_ICON, _ICON)
        row.addWidget(self._icon)
        self.label = QLabel()
        self.label.setFont(_ui_font(12, 500))
        row.addWidget(self.label)
        row.addStretch()
        return row

    def _build_path(self) -> QLabel:
        self.path_label = QLabel()
        self.path_label.setFont(_mono_font(11.5))
        self.path_label.setStyleSheet(f"color: {tokens.Win.TEXT_MUTED};")
        # Cut to fit, so it is never what stops the window getting smaller.
        self.path_label.setMinimumWidth(1)
        return self.path_label

    # -- the first line --------------------------------------------------

    def say_nothing_is_open(self) -> None:
        self._icon.clear()
        self.label.setText("No recording open")
        self.label.setStyleSheet(f"color: {tokens.Win.TEXT_MUTED};")

    def say(self, message: str, *, ok: bool) -> None:
        colour = _C.SAVED_FG if ok else _C.DIRTY_FG
        self.label.setText(message)
        self.label.setStyleSheet(f"color: {colour};")
        self.label.setToolTip(message)
        self._fit_label()
        self._icon.setPixmap(
            design.icon("check" if ok else "pen", QColor(colour)).pixmap(
                QSize(_ICON, _ICON)
            )
        )

    def report(self, message: str, *, ok: bool) -> None:
        """Say something in passing. A refusal stays until there is
        something else to say."""
        self.say(message, ok=ok)
        if ok:
            QTimer.singleShot(_REPORT_MS, self._on_report_over)

    def _on_report_over(self) -> None:
        self.expired.emit()

    def _fit_label(self) -> None:
        # Same reason as the trim readout: without a claimed width the
        # footer's stretch squeezed "Edited — not exported" down to
        # "Edited", which says something quite different.
        #
        # Up to the room there is: a reason a file will not play can be a
        # sentence long, and pushed the buttons off the window. The icon
        # and the gap after it come out of that room.
        room = self._room() - _ICON - _ICON_GAP
        self.label.setMinimumWidth(min(self.label.sizeHint().width(), room))

    # -- the second ------------------------------------------------------

    def show_path(self, path: Path | None) -> None:
        self._path = path
        self._fit_path()

    def _fit_path(self) -> None:
        """Fit the path into whatever the footer left it.

        Elided at the *front*: the end of a path is the filename, which is
        what identifies the recording, and a middle elision would cut the
        one part worth reading.
        """
        full = output.display_path(self._path) if self._path is not None else ""
        metrics = QFontMetrics(self.path_label.font())
        self.path_label.setText(
            metrics.elidedText(full, Qt.TextElideMode.ElideLeft, self._room())
        )
        self.path_label.setToolTip(full)

    def fit(self) -> None:
        """To what a button that now says something longer has left."""
        self._fit_path()
        self._fit_label()
