"""Recording a new snip shortcut."""

from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QKeyEvent, QKeySequence
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget

from ..design import tokens
from ..winchrome import SecondaryButton, _mono_font

# Qt modifier -> the token used in the normalised name. Order is fixed at
# Control, Alt, Shift, Super by the design, because this exact string is what
# both the conflict check and gsettings are keyed on -- a permutation would
# quietly miss a real clash.
_MODIFIER_TOKENS = (
    (Qt.KeyboardModifier.ControlModifier, "Control"),
    (Qt.KeyboardModifier.AltModifier, "Alt"),
    (Qt.KeyboardModifier.ShiftModifier, "Shift"),
    (Qt.KeyboardModifier.MetaModifier, "Super"),
)

# Pressed alone these are the user still reaching for a combination, not a
# combination. Recording ignores them rather than committing on the first
# modifier down.
_BARE_MODIFIER_KEYS = frozenset(
    {
        Qt.Key.Key_Control,
        Qt.Key.Key_Alt,
        Qt.Key.Key_AltGr,
        Qt.Key.Key_Shift,
        Qt.Key.Key_Meta,
        Qt.Key.Key_Super_L,
        Qt.Key.Key_Super_R,
        Qt.Key.Key_CapsLock,
        Qt.Key.Key_NumLock,
        Qt.Key.Key_ScrollLock,
    }
)


def accelerator_from_event(event: QKeyEvent) -> str | None:
    """A key press -> the design's normalised name (`Control+Alt+S`), or None
    if it is not a shortcut yet.

    None means "keep listening": a bare modifier, an unnameable key, or a
    combination with no modifier at all -- the design requires at least one,
    since a bare letter would swallow that key desktop-wide.
    """
    key = event.key()
    if key in _BARE_MODIFIER_KEYS or key == Qt.Key.Key_unknown:
        return None

    name = QKeySequence(key).toString()
    if not name:
        return None
    if len(name) == 1:
        name = name.upper()

    modifiers = event.modifiers()
    tokens_found = [token for flag, token in _MODIFIER_TOKENS if modifiers & flag]
    if not tokens_found:
        return None
    return "+".join(tokens_found + [name])


class ShortcutRecorder(QWidget):
    """The 38px field plus its Record button.

    A plain text input would mean typing the accelerator by hand, which is
    the syntax this window exists to hide.
    """

    recorded = pyqtSignal(str)

    _PULSE_MS = 550  # half of the design's 1.1s opacity cycle

    def __init__(self, shortcut: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._shortcut = shortcut
        self._recording = False
        self._dot_on = True

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)

        self._field = QLabel()
        self._field.setFixedHeight(tokens.WinMetric.RECORDER_H)
        self._field.setFont(_mono_font(13))
        self._field.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row.addWidget(self._field, 1)

        self._button = SecondaryButton("Record")
        self._button.setAccessibleDescription("Records a new snip shortcut")
        self._button.clicked.connect(self._toggle)
        row.addWidget(self._button)

        # Rendered only while recording, per the design -- not a permanently
        # present dot faded in and out.
        self._pulse = QTimer(self)
        self._pulse.setInterval(self._PULSE_MS)
        self._pulse.timeout.connect(self._blink)

        self._refresh()

    def shortcut_value(self) -> str:
        return self._shortcut

    def set_shortcut(self, shortcut: str) -> None:
        self._shortcut = shortcut
        self._refresh()

    def is_recording(self) -> bool:
        return self._recording

    def _refresh(self) -> None:
        win = tokens.Win
        if self._recording:
            dot = tokens.Color.ACCENT if self._dot_on else tokens.Win.TEXT_DISABLED
            self._field.setText(
                f'<span style="color:{dot};">●</span>'
                f'&nbsp;&nbsp;<span style="color:{win.TEXT_MUTED};">'
                "Press a combination…</span>"
            )
            border, fill = tokens.Color.ACCENT, "#22262d"
        else:
            self._field.setText(
                f'<span style="color:{win.TEXT_PRIMARY};">{self._shortcut}</span>'
            )
            border, fill = win.FIELD_BORDER, win.FIELD_BG
        self._field.setStyleSheet(
            f"background: {fill}; border: 1px solid {border};"
            f" border-radius: {tokens.WinMetric.CONTROL_RADIUS}px; padding: 0 11px;"
        )
        self._button.setText("Cancel" if self._recording else "Record")

    def _blink(self) -> None:
        self._dot_on = not self._dot_on
        self._refresh()

    def _toggle(self) -> None:
        if self._recording:
            self._stop()
        else:
            self._start()

    def _start(self) -> None:
        self._recording = True
        self._dot_on = True
        # Grabbed for the duration so the combination being recorded does not
        # also fire whatever currently owns it.
        self.grabKeyboard()
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        self._pulse.start()
        self._refresh()

    def _stop(self) -> None:
        self._recording = False
        self._pulse.stop()
        self.releaseKeyboard()
        self._refresh()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if not self._recording:
            super().keyPressEvent(event)
            return
        if event.key() == Qt.Key.Key_Escape and not event.modifiers():
            # Cancels and keeps the old binding: someone who opened the
            # recorder by accident needs a way out that changes nothing.
            self._stop()
            return
        accelerator = accelerator_from_event(event)
        if accelerator is None:
            return
        self._shortcut = accelerator
        self._stop()
        self.recorded.emit(accelerator)
