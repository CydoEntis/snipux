"""A page's footer's two lines: how the edit stands, and where the file is."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import design, output
from ..design import tokens
from ..winchrome import mono_font, ui_font

_C = tokens.PlayerColor

_ICON = 14
_ICON_GAP = 7
# How long something said in passing stays up.
_REPORT_MS = 4000


@dataclass(frozen=True)
class Outcome:
    path: Path
    # What the folder is to the file: "Exported to", "Opened from".
    word: str
    written: bool
    changed: str
    # What picking another place is called; "" where there is none to pick.
    move: str


class FooterStatus(QWidget):
    # What was said in passing has been up long enough.
    expired = Signal()
    # Where the file is, clicked.
    pathClicked = Signal()
    # What is going on is to stop.
    stopClicked = Signal()
    # Files are to go somewhere else from now on.
    folderChangeWanted = Signal()

    def __init__(self, room: Callable[[], int], *, inline: bool = False):
        """`room` is how wide the footer has room for the two lines to be.
        `inline` is the image editor's: one line, a dot, then the path."""
        super().__init__()
        self._room = room
        self.is_inline = inline
        self._path: Path | None = None
        self._message = ""
        self.is_good = True
        # How far what is going on has come, in percent, while something is.
        self.progress: int | None = None
        self.can_stop = False
        # And how long it will still take, in words.
        self.left = ""
        # Where the picture is, or will be written.
        self.outcome: Outcome | None = None
        # What was last said in passing, how many times something was, and
        # the file it was about.
        self.reported = ""
        self.reports = 0
        self.reported_file: Path | None = None
        self.setStyleSheet("background: transparent;")
        if inline:
            row = self._build_state_row()
            row.insertSpacing(row.count() - 1, 7)
            row.insertWidget(row.count() - 1, self._build_path())
            self.setLayout(row)
            return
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
        button.setFont(ui_font(12, 400) if self.is_inline else mono_font(11.5))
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
        self.progress = None
        self.outcome = None
        self._show(message, tokens.Win.TEXT_MUTED)
        self._icon.hide()

    def say(
        self, message: str, *, ok: bool, progress: int | None = None, can_stop: bool = False,
        left: str = "",
    ) -> None:
        self.is_good, self.progress, self.can_stop = ok, progress, can_stop
        self.left = left
        self.outcome = None
        if self.is_inline:
            self._show(message, tokens.Win.TEXT_MUTED)
            self._icon.setPixmap(_dot("#6f747c" if ok else "#b6e34d"))
        else:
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

    def stands(
        self, path: Path, *, word: str, written: bool = False, changed: str = "",
        move: str = "",
    ) -> None:
        """Beside what is said: where the file at `path` is or would go, as
        `word` has it. `written` is one that this window wrote, and `changed`
        what is still to go into one."""
        self.outcome = Outcome(path, word, written, changed, move)

    def report(self, message: str, *, ok: bool, file: Path | None = None) -> None:
        """Say something in passing. A refusal stays until there is
        something else to say. `file` is one that has just been written."""
        outcome = self.outcome
        self.say(message, ok=ok)
        if ok:
            self.outcome = outcome
            self.reported, self.reported_file = message, file
            self.reports += 1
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
        if self.is_inline:
            room //= 2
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
        room = self._room()
        if self.is_inline:
            room -= self.label.minimumWidth() + _ICON + 3 * _ICON_GAP
        text = metrics.elidedText(full, Qt.TextElideMode.ElideLeft, max(0, room))
        self.path_label.setText(text)
        if self.is_inline:
            self.path_label.setFixedWidth(metrics.horizontalAdvance(text) + 4)
        self.path_label.setToolTip(full)

    def fit(self) -> None:
        """To what a button that now says something longer has left."""
        self._fit_path()
        self._fit_label()


def _dot(colour: str) -> QPixmap:
    ratio = 2
    pixmap = QPixmap(_ICON * ratio, _ICON * ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(colour))
    centre = _ICON * ratio / 2
    painter.drawEllipse(QPointF(centre, centre), 3.5 * ratio, 3.5 * ratio)
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap
