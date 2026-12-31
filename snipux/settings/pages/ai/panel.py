"""One AI app on the page: where it stands, the button that connects it,
and the same done by hand underneath."""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ....i18n import tr
from ....winchrome import ui_font
from ....worker import start_thread
from ... import kit
from ...kit import palette
from .apps import App, Step
from .codeblock import CodeBlock
from .command import Launch
from .status import CONNECTED, MISSING, STALE, ConnectError

_DOT = 8
_NUMBER = 22


class _Reporter(QObject):
    done = Signal(str)     # why it did not work, or "" when it did


class AppPanel(kit.Card):
    def __init__(self, app: App, launch: Launch):
        super().__init__()
        self.app = app
        self.launch = launch
        self.busy = False
        self._said_after = ""
        self.top = _StatusLine()
        self.top.connect_button.clicked.connect(self.connect_app)
        self.top.disconnect_button.clicked.connect(self.disconnect_app)
        self.add(self.top)
        self.add(_by_hand(app.steps, manual_only=app.connector is None))
        self.refresh()

    def status(self) -> str:
        return self.app.connector.status(self.launch) if self.app.connector else ""

    def refresh(self) -> None:
        if self.app.connector is None:
            self.top.show_manual_only()
            return
        self.top.show_status(self.app.name, self.status(), busy=self.busy)

    def connect_app(self) -> None:
        self._run(lambda: self.app.connector.connect(self.launch), self.app.restart)

    def disconnect_app(self) -> None:
        self._run(self.app.connector.disconnect, tr("Disconnected."))

    def _run(self, job, said_after: str) -> None:
        """On a thread of its own: Claude Code's `claude` takes a second or
        two to start."""
        self.busy = True
        self._said_after = said_after
        self.top.say("", ok=True)
        self.refresh()
        reporter = _Reporter()
        # A method of this widget, so the answer comes back on its thread.
        reporter.done.connect(self._finished)
        start_thread(reporter, lambda: reporter.done.emit(_attempt(job)), "ai-connect")

    def _finished(self, why: str) -> None:
        self.busy = False
        self.refresh()
        self.top.say(why or self._said_after, ok=not why)


def _attempt(job) -> str:
    try:
        job()
    except ConnectError as error:
        return str(error)
    return ""


class _StatusLine(QWidget):
    """A dot, where the app stands, and Connect or Disconnect."""

    def __init__(self):
        super().__init__()
        self.dot = _Dot()
        self.state = ""
        self.failed = False
        self.words = kit.label("")
        self.message = kit.description("")
        self.message.hide()
        self.connect_button = kit.Button(tr("Connect"), primary=True)
        self.disconnect_button = kit.Button(tr("Disconnect"))
        line = QHBoxLayout()
        line.setSpacing(10)
        line.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)
        line.addWidget(self.words, 1)
        line.addWidget(self.disconnect_button)
        line.addWidget(self.connect_button)
        column = QVBoxLayout(self)
        column.setContentsMargins(palette.ROW_PAD_H, 16, palette.ROW_PAD_H, 16)
        column.setSpacing(8)
        column.addLayout(line)
        # Under the words, not the dot.
        self.message.setContentsMargins(_DOT + 4 + line.spacing(), 0, 0, 0)
        column.addWidget(self.message)

    def show_status(self, name: str, status: str, *, busy: bool) -> None:
        self.state = status
        self.words.setText(_status_words(name, status))
        self.dot.set_colour(_status_colour(status))
        linked = status in (CONNECTED, STALE)
        self.connect_button.setVisible(status != CONNECTED)
        self.connect_button.setText(tr("Update") if status == STALE else tr("Connect"))
        self.connect_button.setEnabled(status != MISSING and not busy)
        self.disconnect_button.setVisible(linked)
        self.disconnect_button.setEnabled(not busy)

    def show_manual_only(self) -> None:
        self.dot.hide()
        self.words.setText(tr("Any app that supports MCP can use Snipux."))
        self.connect_button.hide()
        self.disconnect_button.hide()

    def say(self, text: str, *, ok: bool) -> None:
        self.failed = not ok
        self.message.setText(text)
        self.message.setStyleSheet("" if ok else f"color: {palette.WARN};")
        self.message.setVisible(bool(text))


def _status_words(name: str, status: str) -> str:
    if status == CONNECTED:
        return tr("Connected. {app} can use Snipux.", app=name)
    if status == STALE:
        return tr("Set up for another copy of Snipux. Update it to use this one.")
    if status == MISSING:
        return tr("{app} was not found on this computer.", app=name)
    return tr("Not connected yet.")


def _status_colour(status: str) -> str:
    return {
        CONNECTED: palette.accent(), STALE: palette.WARN, MISSING: palette.TOGGLE_OFF,
    }.get(status, palette.TEXT_2)


class _Dot(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(_DOT + 4, _DOT + 4)
        self.colour = palette.TEXT_2

    def set_colour(self, colour: str) -> None:
        self.colour = colour
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self.colour))
        painter.drawEllipse(2, 2, _DOT, _DOT)
        painter.end()


def _by_hand(steps: tuple[Step, ...], *, manual_only: bool) -> QWidget:
    holder = QWidget()
    column = QVBoxLayout(holder)
    column.setContentsMargins(palette.ROW_PAD_H, 14, palette.ROW_PAD_H, 18)
    column.setSpacing(14)
    words = tr("How to set it up") if manual_only else tr("Or do it by hand")
    heading = QLabel(words.upper())
    heading.setProperty("kit", "section")
    heading.setFont(ui_font(11, 600))
    column.addWidget(heading)
    for number, step in enumerate(steps, start=1):
        column.addWidget(_step(number, step))
    return holder


def _step(number: int, step: Step) -> QWidget:
    row = QWidget()
    line = QHBoxLayout(row)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(12)
    line.addWidget(_Number(number), 0, Qt.AlignmentFlag.AlignTop)
    words = QVBoxLayout()
    words.setSpacing(8)
    text = kit.description(step.text)
    text.setStyleSheet(f"color: {palette.TEXT};")
    words.addWidget(text)
    if step.code:
        kind = "json" if step.code.startswith("{") else "shell"
        words.addWidget(CodeBlock(step.caption, step.code, kind))
    line.addLayout(words, 1)
    return row


class _Number(QWidget):
    def __init__(self, number: int):
        super().__init__()
        self.number = number
        self.setFixedSize(_NUMBER, _NUMBER)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(palette.BG_CHIP))
        painter.drawEllipse(self.rect())
        painter.setPen(QColor(palette.TEXT))
        painter.setFont(ui_font(12, 600))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, str(self.number))
        painter.end()
