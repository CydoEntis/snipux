"""The recents' window: all of them, or one looked at."""

from __future__ import annotations

from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import QRect, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QKeyEvent, QKeySequence, QMouseEvent, QPainter
from PyQt6.QtWidgets import QStackedLayout, QWidget

from .. import output, platform
from .actions import Action
from .entries import Entry, file_of, is_recording, newest_first
from .line import Line
from .metrics import SCRIM, SCRIM_ALPHA
from .poster import Posters
from .rail import Rail
from .showing import is_left_of, room_on, screen_in_use, show_over
from .stack import Stack
from .viewer import Viewer

_STEPS = {
    Qt.Key.Key_Left: -1, Qt.Key.Key_Up: -1, Qt.Key.Key_Right: 1, Qt.Key.Key_Down: 1,
}
_RAILS: dict[str, type[Rail]] = {"clothesline": Line, "stack": Stack}
_DELETING_KEYS = (Qt.Key.Key_Delete, Qt.Key.Key_Backspace)


class RecentsOverlay(QWidget):
    """Closes on Escape, on a click beside the cards, or when another window
    takes the keyboard. `style` is one of `tokens.RECENTS_STYLES`."""

    acted = pyqtSignal(object, object)      # an Action, an Entry

    def __init__(
        self, copied: list[output.CopiedItem], saved: list[Path], style: str = "clothesline"
    ):
        super().__init__(None, Qt.WindowType.Tool
                         | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("Snipux history")
        # Before the native window exists. Only where a desktop would
        # otherwise grow it into place over what it covers.
        platform.current.skip_map_animation(self)
        self._entries: list[Entry] = []
        # Only close on losing the keyboard once it has actually been here:
        # the deactivation before the first activation is the tray's own, not
        # the user leaving.
        self._was_active = False
        self._build(_RAILS[style](self))
        self.refresh(copied, saved)

    def _build(self, rail: Rail) -> None:
        self.rail = rail
        self.rail.opened.connect(self.look_at)
        self.rail.acted.connect(self.acted)
        self.viewer = Viewer(self)
        self.viewer.acted.connect(self.acted)
        self.viewer.stepped.connect(self._step)
        self._stack = QStackedLayout(self)
        self._stack.addWidget(self.rail)
        self._stack.addWidget(self.viewer)
        self._posters = Posters(self)
        self._posters.made.connect(self._show_poster)

    # -- what there is -----------------------------------------------------

    def refresh(self, copied: list[output.CopiedItem], saved: list[Path]) -> None:
        place = self._place()
        self._entries = newest_first(copied, saved)
        self.rail.hang(self._entries)
        if place is not None:
            self._after_looking_at(place)
        if self.isVisible():
            self._want_posters()

    def _after_looking_at(self, place: int) -> None:
        """What was being looked at may be gone: then it is the next one along."""
        if not self._entries:
            self.back()
        elif self.viewer.entry not in self._entries:
            self.look_at(self._entries[min(place, len(self._entries) - 1)])
        else:
            self.look_at(self.viewer.entry)

    def _want_posters(self) -> None:
        self._posters.make([file_of(entry) for entry in self._entries if is_recording(entry)])

    def _show_poster(self) -> None:
        self.rail.hang(self._entries)
        if self.is_looking:
            self.look_at(self.viewer.entry)

    # -- looking at one ----------------------------------------------------

    @property
    def is_looking(self) -> bool:
        return self._stack.currentWidget() is self.viewer

    def look_at(self, entry: Entry) -> None:
        place = self._entries.index(entry)
        self.viewer.look_at(
            entry,
            before=place > 0,
            after=place < len(self._entries) - 1,
            can_pin=platform.current.can_pin(),
        )
        self._stack.setCurrentWidget(self.viewer)
        self.setFocus()
        self.update()

    def back(self) -> None:
        self._stack.setCurrentWidget(self.rail)
        self.update()
        if self.viewer.entry is not None:
            self.rail.hold(self.viewer.entry)

    def _place(self) -> int | None:
        if not self.is_looking or self.viewer.entry not in self._entries:
            return None
        return self._entries.index(self.viewer.entry)

    def _step(self, by: int) -> None:
        place = self._place()
        if place is None:
            self.rail.step(by)
        elif 0 <= place + by < len(self._entries):
            self.look_at(self._entries[place + by])

    def _current(self) -> Entry | None:
        return self.viewer.entry if self.is_looking else self.rail.current()

    def _act(self, action: Action) -> None:
        entry = self._current()
        if entry is not None:
            self.acted.emit(action, entry)

    # -- on screen ----------------------------------------------------------

    def show_over_active_screen(self, tray: QRect = QRect()) -> None:
        """`tray` is where the tray icon is, where that is known. Logical,
        virtual-desktop coordinates."""
        screen = screen_in_use()
        if isinstance(self.rail, Stack) and screen is not None:
            self.rail.keep_to(room_on(screen), on_left=is_left_of(tray, screen.geometry()))
        show_over(self, screen)
        self.rail.step(0)
        self._want_posters()

    def is_gone(self) -> bool:
        """Whether Qt has deleted it. For whoever keeps it to ask when
        `destroyed` says one went, which need not be the one it still has.

        Asked from a bound method, never known from a lambda holding this:
        when both are garbage together Python clears the lambda's variables
        first, `destroyed` then calls it, and that is fatal.
        """
        return sip.isdeleted(self)

    def _leave(self) -> None:
        if self.is_looking:
            self.back()
        else:
            self.close()

    # -- events ------------------------------------------------------------

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._leave()
        elif event.key() in _STEPS:
            self._step(_STEPS[event.key()])
        elif event.key() in _DELETING_KEYS:
            self._act(Action.DELETE)
        elif event.matches(QKeySequence.StandardKey.Copy):
            self._act(Action.COPY)
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        # On the release: a press that closed this would leave its release to
        # whatever is underneath.
        event.accept()
        self._leave()

    def changeEvent(self, event) -> None:
        if event.type() == event.Type.ActivationChange:
            if self.isActiveWindow():
                self._was_active = True
            elif self._was_active:
                self.close()
        super().changeEvent(event)

    def closeEvent(self, event) -> None:
        self._posters.stop()
        super().closeEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        scrim = QColor(SCRIM)
        scrim.setAlphaF(SCRIM_ALPHA if self.is_looking else self.rail.SCRIM_ALPHA)
        painter.fillRect(self.rect(), scrim)
        painter.end()
