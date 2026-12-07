"""A page's footer's two lines: how the edit stands, and where the file is."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import design, output
from ..design import tokens
from ..winchrome import mono_font, ui_font

_C = tokens.PlayerColor

_ICON = 14
_ICON_GAP = 7
# How long something said in passing stays up.
_REPORT_MS = 4000


class FooterStatus(QWidget):
    # What was said in passing has been up long enough.
    expired = Signal()
    # Where the file is, clicked.
    pathClicked = Signal()

    def __init__(self, room: Callable[[], int]):
        """`room` is how wide the footer has room for the two lines to be."""
        super().__init__()
        self._room = room
        self._path: Path | None = None
        self._message = ""
        self.setStyleSheet("background: transparent;")
        stack = QVBoxLayout(self)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(3)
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
        self.label.setFont(ui_font(12, 500))
        row.addWidget(self.label)
        row.addStretch()
        return row

    def _build_path(self) -> QPushButton:
        # Clickable, because users go looking for the file: the answer is in
        # the window and it is actionable.
        self.path_label = button = QPushButton()
        button.setFlat(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFont(mono_font(11.5))
        button.setStyleSheet(
            f"QPushButton {{ border: none; background: transparent; text-align: left;"
            f" color: {tokens.Win.TEXT_MUTED}; padding: 0; }}"
            f"QPushButton:hover {{ color: {tokens.Win.TEXT_SECONDARY};"
            " text-decoration: underline; }"
        )
        # The text's own height: a push button's is twice that, which set
        # the two lines apart and the second against the window's edge.
        button.setFixedHeight(QFontMetrics(button.font()).height() + 2)
        # Cut to fit, so it is never what stops the window getting smaller.
        button.setMinimumWidth(1)
        button.clicked.connect(self.pathClicked)
        return button

    # -- the first line --------------------------------------------------

    def say_plainly(self, message: str) -> None:
        """Neither good nor bad."""
        self._show(message, tokens.Win.TEXT_MUTED)
        self._icon.hide()

    def say(self, message: str, *, ok: bool) -> None:
        colour = _C.SAVED_FG if ok else _C.DIRTY_FG
        self._show(message, colour)
        self._icon.setPixmap(
            design.icon("check" if ok else "pen", QColor(colour)).pixmap(
                QSize(_ICON, _ICON)
            )
        )
        self._icon.show()

    def _show(self, message: str, colour: str) -> None:
        self._message = message
        self.label.setText(message)
        self.label.setStyleSheet(f"color: {colour};")
        self.label.setToolTip(message)
        self._fit_label()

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
        #
        # Past that room it is cut short where it shows, with the whole of
        # it in the tooltip: in French or German a message runs a third
        # longer, and was cut off at the edge of the label mid-word.
        room = self._room() - _ICON - _ICON_GAP
        metrics = QFontMetrics(self.label.font())
        self.label.setText(metrics.elidedText(self._message, Qt.TextElideMode.ElideRight, room))
        self.label.setMinimumWidth(min(self.label.sizeHint().width(), room))

    # -- the second ------------------------------------------------------

    def show_path(self, path: Path | None) -> None:
        self._path = path
        self.path_label.setEnabled(path is not None)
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
