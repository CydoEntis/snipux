"""One shortcut: what it does, whether it is clear, and its keys."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ....i18n import tr
from ....winchrome import ui_font
from ... import kit
from ...kit import palette
from . import clashes
from .capturebox import WIDTH, CaptureBox

_KEYS_W = 170
_CHANGE_MIN_W = 84
_CHANGE_PAD = 40     # both sides of the word
_CANCEL_W = 80
_GAP = 4
_CONTROL_W = WIDTH + _GAP + _CANCEL_W
_UNSET_DOT = "#5A6069"


class StatusLine(QWidget):
    """A coloured dot and a few words."""

    def __init__(self):
        super().__init__()
        self.status = clashes.Status(clashes.UNSET, "")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 4, 0, 0)
        row.setSpacing(6)
        self._dot = QLabel()
        self._dot.setFixedSize(7, 7)
        self.words = QLabel()
        self.words.setFont(ui_font(12, 500))
        # What holds a key is named by somebody else's config.
        self.words.setTextFormat(Qt.TextFormat.PlainText)
        self.words.setWordWrap(True)
        row.addWidget(self._dot, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.words, 1)

    def show_status(self, status: clashes.Status) -> None:
        self.status = status
        self.words.setText(status.text)
        self.restyle()

    def restyle(self) -> None:
        colour = {
            clashes.OK: palette.accent(),
            clashes.WARN: palette.WARN,
        }.get(self.status.kind, palette.TEXT_2)
        dot = _UNSET_DOT if self.status.kind == clashes.UNSET else colour
        self.words.setStyleSheet(f"color: {colour}; background: transparent;")
        self._dot.setStyleSheet(f"background: {dot}; border-radius: 3px;")


class _Control(QWidget):
    """As wide as the capture box and Cancel whichever is showing, so the row
    does not move, and can tell when to drop them under the words."""

    def sizeHint(self) -> QSize:
        return QSize(_CONTROL_W, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()


def _change_width(button: kit.Button) -> int:
    """Room for either of its two words, the same on every row. Measured
    from the font: the window's stylesheet, and so its padding, is not on
    the button yet."""
    metrics = QFontMetrics(button.font())
    words = (tr("Change"), tr("Set"))
    return max(_CHANGE_MIN_W, *(metrics.horizontalAdvance(w) + _CHANGE_PAD for w in words))


class ShortcutRow(kit.SettingRow):
    """Shows the keys with Change and ×, or the capture box with Cancel.

    `chosen` carries a new combination, or "" for none.
    """

    listening_started = Signal()
    chosen = Signal(str)

    def __init__(
        self, name: str, note: str, *, unset: str, clearable: bool, badge: str = ""
    ):
        super().__init__(name, note, badge=badge)
        self.name = name
        self.unset = unset
        self.clearable = clearable
        self.listening = False
        self.status = StatusLine()
        words = self.description.parentWidget().layout()
        # Above the stretch that centres the words.
        words.insertWidget(words.count() - 1, self.status)
        control = _Control()
        control.setFixedWidth(_CONTROL_W)
        layout = QHBoxLayout(control)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._build_idle())
        layout.addWidget(self._build_listening())
        self.set_control(control)

    def _build_idle(self) -> QWidget:
        self._idle = QWidget()
        row = QHBoxLayout(self._idle)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(_GAP)
        row.addStretch()
        self.keys = kit.KeyCombo()
        self.keys.setMinimumWidth(_KEYS_W)
        row.addWidget(self.keys)
        row.addSpacing(palette.ROW_GAP - _GAP)
        row.addWidget(self._build_actions())
        row.addStretch()
        self._place_keys(under_the_words=False)
        return self._idle

    def _place_keys(self, *, under_the_words: bool) -> None:
        """Against the right edge beside the words, the left one under them."""
        row = self._idle.layout()
        row.setStretch(0, 0 if under_the_words else 1)
        row.setStretch(row.count() - 1, 1 if under_the_words else 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place_keys(under_the_words=self.is_stacked())

    def _build_actions(self) -> QWidget:
        actions = QWidget()
        row = QHBoxLayout(actions)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(_GAP)
        row.addStretch()
        self.change = kit.Button("")
        self.change.clicked.connect(self.start)
        row.addWidget(self.change)
        self.clear = kit.IconButton("close", tr("Clear {name} shortcut", name=self.name))
        self.clear.clicked.connect(lambda: self.chosen.emit(""))
        # Its place is kept when there is nothing to clear, so rows line up.
        policy = self.clear.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.clear.setSizePolicy(policy)
        row.addWidget(self.clear)
        actions.setFixedWidth(_change_width(self.change) + _GAP + self.clear.width())
        return actions

    def _build_listening(self) -> QWidget:
        self._listening = QWidget()
        row = QHBoxLayout(self._listening)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(_GAP)
        row.addStretch()
        self.box = CaptureBox(self.name, clearable=self.clearable)
        self.box.captured.connect(self._finish)
        self.box.cleared.connect(lambda: self._finish(""))
        self.box.cancelled.connect(self.stop)
        row.addWidget(self.box)
        self.cancel = kit.Button(tr("Cancel"))
        self.cancel.setFixedWidth(_CANCEL_W)
        # Taking focus would cancel before the click landed; Esc is its key.
        self.cancel.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.cancel.clicked.connect(self.stop)
        row.addWidget(self.cancel)
        self._listening.hide()
        return self._listening

    def show_keys(self, shortcut: str | None) -> None:
        self.keys.set_keys(shortcut)
        self.change.setText(tr("Change") if shortcut else tr("Set"))
        self.change.setAccessibleName(
            tr("Change {name} shortcut", name=self.name)
            if shortcut else tr("Set {name} shortcut", name=self.name)
        )
        self.clear.setVisible(bool(shortcut) and self.clearable)

    def start(self) -> None:
        self.listening_started.emit()
        self.listening = True
        self.box.reset()
        self._listening.show()
        self.box.setFocus(Qt.FocusReason.OtherFocusReason)
        self._idle.hide()

    def stop(self) -> None:
        if not self.listening:
            return
        self.listening = False
        had_focus = self.box.hasFocus()
        self._idle.show()
        if had_focus:
            self.change.setFocus(Qt.FocusReason.OtherFocusReason)
        self._listening.hide()

    def _finish(self, shortcut: str) -> None:
        self.stop()
        self.chosen.emit(shortcut)

    def hideEvent(self, event) -> None:
        self.stop()
        super().hideEvent(event)
