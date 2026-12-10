"""The recents' window: all of them, or one looked at."""

from __future__ import annotations

from pathlib import Path

import shiboken6
from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QImage, QKeyEvent, QKeySequence, QMouseEvent, QPainter, QRegion
from PySide6.QtWidgets import QStackedLayout, QWidget

from .. import output, platform
from ..i18n import tr
from .actions import Action
from .combining import CombinePage, Picked, PickedBar
from .comparing import ComparePage
from .dragging import drag_out
from .entries import Entry, file_of, is_recording, newest_first
from .line import Line
from .metrics import EMPTY, READING, SCRIM, SCRIM_ALPHA
from .poster import Posters
from .rail import Rail
from .search import SearchBox, WordIndex, matching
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

    acted = Signal(object, object)      # an Action, an Entry
    joined = Signal(object, QImage)     # Action.COPY or Action.EDIT
    compared = Signal(object, QImage)   # Action.COPY or Action.EDIT

    def __init__(
        self,
        copied: list[output.CopiedItem],
        saved: list[Path],
        style: str = "clothesline",
        words: WordIndex | None = None,
    ):
        super().__init__(None, Qt.WindowType.Tool
                         | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle(tr("Snipux history"))
        # Before the native window exists. Only where a desktop would
        # otherwise grow it into place over what it covers.
        platform.current.skip_map_animation(self)
        # All there are, and those of them that are shown.
        self._all: list[Entry] = []
        self._entries: list[Entry] = []
        self._picked = Picked()
        # Only close on losing the keyboard once it has actually been here:
        # the deactivation before the first activation is the tray's own, not
        # the user leaving.
        self._was_active = False
        self._is_aside = False
        self._words = words or WordIndex(None, self)
        self._words.changed.connect(self._on_words)
        self._build(_RAILS[style](self))
        self.refresh(copied, saved)

    def _build(self, rail: Rail) -> None:
        self.rail = rail
        self.rail.opened.connect(self.look_at)
        self.rail.acted.connect(self.acted)
        self.rail.dragged.connect(self._drag_out)
        self.rail.picked.connect(self._pick)
        self.search = SearchBox(self)
        self.search.wanted.connect(self._on_search)
        self.search.left.connect(self._to_the_cards)
        self.bar = PickedBar(self)
        self.bar.joining.connect(self._join)
        self.bar.comparing.connect(self._compare)
        self.bar.cleared.connect(self._clear_picked)
        self.rail.carry(self.search, self.bar)
        self.viewer = Viewer(self)
        self.viewer.acted.connect(self.acted)
        self.viewer.stepped.connect(self._step)
        self.combining = CombinePage(self)
        self.combining.acted.connect(self.joined)
        self.combining.left.connect(self.back)
        self.comparing = ComparePage(self)
        self.comparing.acted.connect(self.compared)
        self.comparing.left.connect(self.back)
        self._stack = QStackedLayout(self)
        self._stack.addWidget(self.rail)
        self._stack.addWidget(self.viewer)
        self._stack.addWidget(self.combining)
        self._stack.addWidget(self.comparing)
        self._posters = Posters(self)
        self._posters.made.connect(self._show_poster)

    # -- what there is -----------------------------------------------------

    def refresh(self, copied: list[output.CopiedItem], saved: list[Path]) -> None:
        place = self._place()
        self._all = newest_first(copied, saved)
        self._picked.keep_only(self._all)
        self._show_matching(falls=True)
        self._show_picked()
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

    # -- searching ---------------------------------------------------------

    def _show_matching(self, *, falls: bool) -> None:
        wanted = self.search.text()
        self._entries = matching(self._all, wanted, self._words.words_of)
        self.rail.empty = self._said_of_nothing(wanted)
        self.rail.hang(self._entries, falls=falls)

    def _said_of_nothing(self, wanted: str) -> str:
        if not wanted.strip():
            return EMPTY
        if self._words.is_reading:
            return READING
        return tr("Nothing has “{wanted}” in it.", wanted=wanted.strip())

    def _on_search(self, wanted: str) -> None:
        if wanted.strip():
            self._words.read(self._all)
        self._show_matching(falls=False)

    def _on_words(self) -> None:
        if self.search.text().strip():
            self._show_matching(falls=False)

    def _to_the_cards(self) -> None:
        self.setFocus()
        self.rail.step(0)

    # -- joining some ------------------------------------------------------

    def _pick(self, entry: Entry) -> None:
        self._picked.toggle(entry)
        self._show_picked()

    def _clear_picked(self) -> None:
        self._picked.clear()
        self._show_picked()

    def _show_picked(self) -> None:
        picks = self._picked.entries
        self.rail.show_picked(picks)
        self.bar.show_count(len(picks))
        self.rail.place_carried()
        if (self.is_combining and len(picks) < 2) or (self.is_comparing and len(picks) != 2):
            self.back()

    def _join(self) -> None:
        if self.combining.show_joined(self._picked.entries):
            self._stack.setCurrentWidget(self.combining)
            self.setFocus()
            self.update()

    @property
    def is_combining(self) -> bool:
        return self._stack.currentWidget() is self.combining

    # -- comparing two -----------------------------------------------------

    def _compare(self) -> None:
        if len(self._picked.entries) != 2:
            return
        self.comparing.compare(self._picked.entries)
        self._stack.setCurrentWidget(self.comparing)
        self.setFocus()
        self.update()

    @property
    def is_comparing(self) -> bool:
        return self._stack.currentWidget() is self.comparing

    @property
    def _is_making(self) -> bool:
        """Showing what several of them make, where keys for one mean nothing."""
        return self.is_combining or self.is_comparing

    # -- posters -----------------------------------------------------------

    def _want_posters(self) -> None:
        self._posters.make([file_of(entry) for entry in self._entries if is_recording(entry)])

    def _show_poster(self) -> None:
        self.rail.hang(self._entries, falls=False)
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
        self.comparing.stop()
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
        if self._is_making:
            return
        if place is None:
            self.rail.step(by)
        elif 0 <= place + by < len(self._entries):
            self.look_at(self._entries[place + by])

    def _current(self) -> Entry | None:
        if self._is_making:
            return None
        return self.viewer.entry if self.is_looking else self.rail.current()

    def _is_on_rail(self) -> bool:
        return self._stack.currentWidget() is self.rail

    def _pick_current(self) -> None:
        entry = self._current()
        if entry is not None and self._is_on_rail():
            self._pick(entry)

    def _copy(self) -> None:
        if self.is_combining:
            self.combining.copy()
        elif self.is_comparing:
            self.comparing.copy()
        else:
            self._act(Action.COPY)

    def _act(self, action: Action) -> None:
        entry = self._current()
        if entry is not None:
            self.acted.emit(action, entry)

    # -- dragging one out --------------------------------------------------

    def _drag_out(self, entry: Entry) -> None:
        """Out of the way while it goes, so that what is underneath can be
        dropped on; gone once it is, and back if nothing took it."""
        self._step_aside(True)
        taken = drag_out(entry, self)
        self._step_aside(False)
        if taken:
            self.close()
        else:
            self.activateWindow()

    def _step_aside(self, aside: bool) -> None:
        # Still there, and not hidden: a drag ends with the window it came
        # from on some desktops. A mask is what neither shows nor takes the
        # mouse on all of them, and it cannot be empty.
        self._is_aside = aside
        self.rail.setVisible(not aside)
        if aside:
            self.setMask(QRegion(0, 0, 1, 1))
        else:
            self.clearMask()
        self.update()

    # -- on screen ----------------------------------------------------------

    def show_over_active_screen(self, tray: QRect = QRect()) -> None:
        """`tray` is where the tray icon is, where that is known. Logical,
        virtual-desktop coordinates."""
        screen = screen_in_use()
        if isinstance(self.rail, Stack) and screen is not None:
            self.rail.keep_to(room_on(screen), on_left=is_left_of(tray, screen.geometry()))
        self.rail.drop_in()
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
        return not shiboken6.isValid(self)

    def _leave(self) -> None:
        if self.is_looking or self._is_making:
            self.back()
        elif self._picked.entries:
            self._clear_picked()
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
        elif event.key() == Qt.Key.Key_Insert:
            self._pick_current()
        elif event.matches(QKeySequence.StandardKey.Copy):
            self._copy()
        elif self._is_on_rail() and _is_typing(event):
            self.search.begin(event.text())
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
            elif self._was_active and not self._is_aside:
                self.close()
        super().changeEvent(event)

    def closeEvent(self, event) -> None:
        if self._is_aside:
            # The drag is from this window, and would be left with none.
            event.ignore()
            return
        self._posters.stop()
        self._words.stop()
        self.comparing.stop()
        super().closeEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        scrim = QColor(SCRIM)
        scrim.setAlphaF(self._darkness())
        painter.fillRect(self.rect(), scrim)
        painter.end()

    def _darkness(self) -> float:
        if self._is_aside:
            return 0.0
        return SCRIM_ALPHA if not self._is_on_rail() else self.rail.SCRIM_ALPHA


def _is_typing(event: QKeyEvent) -> bool:
    held = event.modifiers() & ~(
        Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.KeypadModifier
    )
    return not held and event.text().isprintable() and bool(event.text().strip())
