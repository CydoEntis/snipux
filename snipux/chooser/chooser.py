"""The chooser: the row, its hint and its tab as one surface."""

from __future__ import annotations

from PyQt6.QtCore import QPoint, QRectF, QSizeF, Qt, pyqtSignal
from PyQt6.QtWidgets import QWidget

from snipux.design import tokens
from snipux.flowbars import MenuReopenGuard

from .choices import Choices
from .destinations import is_destination
from .menu import _Menu
from .modes import RowSpec, mode_rows
from .pieces import Pieces


class Chooser(QWidget):
    """The whole surface and its phases.

    Two phases. **choosing**: the row and its hint pill. **collapsed**: the
    tab, once a selection exists. `OverlayWindow` moves between them
    (`collapse`, `reopen`), because only it knows when a selection exists;
    picking a mode never changes the phase, because picking a mode does not
    arm it.

    Everything positions against `set_screen`'s rect, the monitor the
    overlay hands over -- never the virtual desktop, which on a staggered
    desk puts the row in a gap between screens.
    """

    modeChosen = pyqtSignal(str)
    fireImmediately = pyqtSignal(str)
    cancelled = pyqtSignal()
    kindChanged = pyqtSignal(str)
    afterChanged = pyqtSignal(str)
    delayChanged = pyqtSignal(str)
    reuseLastRegionChanged = pyqtSignal(bool)
    hideSensitiveChanged = pyqtSignal(bool)
    # The record side's equivalent: whether the pointer is filmed.
    recordCursorChanged = pyqtSignal(bool)

    def __init__(self, parent=None, *, screen_rect: QRectF | None = None, origin=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self._choices = Choices()
        self._phase = "choosing"
        self._menu: _Menu | None = None
        # See MenuReopenGuard: without it, clicking the chip to close
        # this menu reopens it, because the press that dismissed the
        # popup reaches the chip only once the popup has gone.
        self._menu_guard = MenuReopenGuard()
        # The control whose explanation the hint pill is borrowed for.
        self._explaining: QWidget | None = None

        self._pieces = Pieces(parent)
        self.row = self._pieces.row
        self.hint = self._pieces.hint
        self.tab = self._pieces.tab
        self._listen()

        self._screen_rect = screen_rect
        self._origin = origin or QPoint(0, 0)
        self._refresh()

    def _listen(self) -> None:
        row = self.row
        row.stills.picked.connect(self.set_kind)
        row.record.picked.connect(self.set_kind)
        row.mode_chip.clicked.connect(self._toggle_menu)
        row.destination.clicked.connect(self.cycle_after)
        row.hide_flag.toggled.connect(self._on_hide_toggled)
        row.cursor_flag.toggled.connect(self._on_cursor_toggled)
        row.delay_flag.clicked.connect(self.cycle_delay)
        self.tab.clicked.connect(self.reopen)
        for control in (
            row.stills, row.record, row.destination,
            row.hide_flag, row.cursor_flag, row.delay_flag,
        ):
            control.hovered.connect(self._on_control_hovered)
            control.explained_by_pill = True
        # The pill under the row is already naming this one's mode.
        row.mode_chip.explained_by_pill = True

    # -- state -----------------------------------------------------------

    @property
    def record_cursor(self) -> bool:
        """Whether the pointer will be filmed."""
        return self.row.cursor_flag.is_armed()

    @property
    def mode(self) -> str:
        return self._choices.mode

    @property
    def after(self) -> str:
        return self._choices.after

    @property
    def delay(self) -> str:
        return self._choices.delay

    @property
    def phase(self) -> str:
        return self._phase

    @property
    def kind(self) -> str:
        return self._choices.kind

    @property
    def reuse_last_region(self) -> bool:
        """Whether this snip is on Last region -- what the stored
        reuse-last-region preference means now it is a mode."""
        return self._choices.is_last_region

    @property
    def hide_sensitive(self) -> bool:
        return self.row.hide_flag.is_armed()

    @property
    def hide_sensitive_available(self) -> bool:
        return self.row.hide_flag.is_available()

    # Read by test_overlay.py, which asks what the overlay told its chooser.
    @property
    def _browser_available(self) -> bool:
        return self._choices.browser_available

    def _unavailable_reason(self, mode: str) -> str | None:
        return self._choices.unavailable_reason(mode)

    def set_mode(self, mode: str, *, announce: bool = True) -> None:
        """Adopt `mode`, and by default announce it. Never arms it.

        Announcing is how the overlay hears a pick: `fireImmediately` for a
        mode with nothing left to aim at, `modeChosen` for the rest. Neither
        collapses the row. It stays up until the user drags or clicks a
        window, and the overlay collapses it once a selection exists.

        `announce=False` adopts a value another surface already acted on --
        the floating bar's mode popover -- without sending it straight back.

        A pick onto or off Last region is also `reuseLastRegionChanged`,
        because that is what the next snip opens on (`set_reuse_last_region`).
        """
        if not self._choices.can_pick(mode):
            # A greyed row already ignores its click; a stray shortcut key
            # has to leave the mode alone the same way.
            return
        was_last_region = self.reuse_last_region
        self._choices.mode = mode
        self._refresh()
        if not announce:
            return
        is_last_region = mode == tokens.LAST_REGION_MODE
        if is_last_region != was_last_region:
            self.reuseLastRegionChanged.emit(is_last_region)
        if self._choices.fires_immediately(mode):
            self.fireImmediately.emit(mode)
        else:
            self.modeChosen.emit(mode)

    def set_browser_available(self, available: bool) -> None:
        """Say whether Browser has a page to capture.

        Set from outside rather than looked up here: this widget is Qt and
        `tokens` only -- no platform calls -- which is what lets its tests
        decide the answer instead of inheriting whatever is open.
        """
        self._choices.browser_available = bool(available)
        self._refresh()

    def set_active_window_available(
        self, available: bool, reason: str = tokens.ACTIVE_WINDOW_UNAVAILABLE
    ) -> None:
        """Say whether Active window has a window to take, and if not, why.
        Only the caller knows which reason is true: the platform cannot name
        a focused window at all, or it can and found nothing.
        """
        self._choices.active_window_reason = None if available else reason
        self._refresh()

    def set_monitor_count(self, count: int) -> None:
        """Say how many monitors the host window covers, which decides
        whether a monitor mode fires on the pick and what the hint says."""
        self._choices.monitor_count = max(1, int(count))
        self._refresh()

    def set_last_region(
        self, size: QSizeF | None, reason: str = tokens.LAST_REGION_NONE
    ) -> None:
        """Say what Last region would restore: the logical size of the
        previous capture's rectangle as it lands on this desk, or None and
        why not.

        Set from outside, like `set_browser_available`: the overlay knows
        what was stored and which monitors the frame covers. A Last region
        that stops being possible while chosen falls back to Region.
        """
        self._choices.set_last_region(size, reason)
        self._refresh()

    def set_reuse_last_region(self, on: bool) -> None:
        """Seed whether this snip opens on Last region. Never emits.

        The stored preference predates Last region being a mode: it was a
        toggle on the row meaning "open on the last region". Picking the mode
        is that same choice now, so someone who had it on still opens on
        their region, and picking another mode turns it off.

        Stills only, as the toggle was: opening a recording on a rectangle
        would arm the recording. Seed the kind and `set_last_region` first;
        with nothing to restore the row is greyed and Region stands.
        """
        if on:
            self._choices.open_on_last_region()
        else:
            self._choices.leave_last_region()
        self._refresh()

    def set_hide_sensitive(self, on: bool) -> None:
        """Seed Hide sensitive from stored config. Never emits."""
        self.row.hide_flag.set_armed(on)
        self._refresh()

    def set_record_cursor(self, on: bool) -> None:
        """Seed the pointer flag from stored config. Never emits -- the
        same split every other control here keeps between being told and
        being clicked."""
        self.row.cursor_flag.set_armed(on)
        self._refresh()

    def set_record_cursor_available(self, available: bool, reason: str = "") -> None:
        """Say whether this platform can honour the flag at all. Greyed
        with a reason rather than hidden, for the same reason Hide
        sensitive is: a control that silently does nothing reads as the app
        being broken, where a greyed one with a sentence reads as a
        limit."""
        self.row.cursor_flag.set_unavailable_reason(reason)
        self.row.cursor_flag.set_available(available)
        self._refresh()

    def set_hide_sensitive_available(self, available: bool, reason: str = "") -> None:
        """Say whether this machine can read text out of a capture. Greyed
        with a reason rather than hidden, so a missing feature is not taken
        for a broken one."""
        self.row.hide_flag.set_unavailable_reason(reason)
        self.row.hide_flag.set_available(available)
        self._refresh()

    def _on_hide_toggled(self, on: bool) -> None:
        self._refresh()
        self.hideSensitiveChanged.emit(on)

    def _on_cursor_toggled(self, on: bool) -> None:
        self._refresh()
        self.recordCursorChanged.emit(on)

    def set_record_after_default(self, after: str) -> None:
        """Seed what the record side opens on, from Settings. Applied on the
        next switch to the record side, or now if already on it."""
        if not is_destination("record", after):
            return
        self._choices.record_after_default = after
        if self.kind == "record":
            self._choices.after = after
            self._refresh()

    def set_after(self, after: str) -> None:
        """Adopt `after` as this snip's destination.

        Emits `afterChanged` on a real change only, which is what
        `OverlayWindow` persists from; seeding with the stored value is then
        never mistaken for the user choosing something.
        """
        if after == self.after:
            return
        self._choices.after = after
        self._refresh()
        self.afterChanged.emit(after)

    def cycle_after(self) -> None:
        """The destination icon's click: the next of this side's
        destinations, wrapping."""
        self.set_after(self._choices.next_after())

    def set_delay(self, delay: str) -> None:
        """Adopt `delay` as the countdown before this snip's grab.

        Emits `delayChanged` on a real change only. Without the signal the
        row's delay was a value nothing downstream ever read: the overlay
        kept its own copy, fed only by the floating bar's popover, so a
        delay picked here showed as set and the capture happened at once
        anyway (#73). The guard is what lets the overlay seed this back
        from the popover without the change bouncing between the two.
        """
        if delay not in tokens.DELAYS or delay == self.delay:
            return
        self._choices.delay = delay
        self._refresh()
        self.delayChanged.emit(delay)

    def cycle_delay(self) -> None:
        """Delay's click: the next of `tokens.DELAYS`, wrapping to none."""
        self.set_delay(self._choices.next_delay())

    def set_kind(self, kind: str) -> None:
        """Stills or record. Only `kind` changes, unless the current mode or
        destination means nothing on the new side, in which case it snaps
        to one that does -- assigned directly, so the snap never announces.

        Coming back to stills restores the destination that side had. The
        vocabularies overlap on `instant` and `save`, so a stills `edit`
        displaced on the way out used to stay displaced on the way back:
        flip twice and screenshots were silently Instant, which finishes the
        snip on the release of the drag. Reported as "sometimes it just
        instant captures when i drag the region".

        Emits `kindChanged` on every real flip, which is what persists it.
        """
        if kind not in ("stills", "record") or kind == self.kind:
            return
        self._choices.flip_to(kind)
        self._refresh()
        self.kindChanged.emit(kind)

    def collapse(self) -> None:
        """Down to the tab. The overlay's call, once a selection exists."""
        self._close_menu()
        self._phase = "collapsed"
        self._layout()

    def reopen(self) -> None:
        """Back to the row, with every choice as it was."""
        self._phase = "choosing"
        self._layout()

    # -- keyboard --------------------------------------------------------

    def handle_key(
        self, key: int, text: str, modifiers=Qt.KeyboardModifier.NoModifier
    ) -> bool:
        """Returns True if the key was the chooser's.

        The mode letters, Shift+R for Last region, Space to reopen the row
        from the tab, and Escape -- which closes the menu when one is open
        and otherwise cancels the snip.
        """
        if key == Qt.Key.Key_Escape:
            if self._close_menu():
                return True
            self.cancelled.emit()
            return True
        if key == Qt.Key.Key_Space and self._phase == "collapsed":
            self.reopen()
            return True
        letter = (text or "").upper()
        if letter == "R" and bool(modifiers & Qt.KeyboardModifier.ShiftModifier):
            self._close_menu()
            self.set_mode(tokens.LAST_REGION_MODE)
            return True
        mode = tokens.MODE_KEYS.get(letter)
        if mode is not None:
            self._close_menu()
            self.set_mode(mode)
            return True
        return False

    # -- the mode menu ---------------------------------------------------

    def _mode_rows(self) -> tuple[list[RowSpec], RowSpec]:
        return mode_rows(self._choices)

    def _toggle_menu(self) -> None:
        if self._close_menu():
            return
        if self._menu_guard.blocks_reopen(self.row.mode_chip):
            return
        rows, last_region = self._mode_rows()
        menu = _Menu(rows, last_region, self.mode, self.row)
        # The press that closes the menu does nothing else, as in the spec:
        # replayed, a click on the chip would reopen the menu it just closed,
        # and a press on the frame would start a drag nobody meant.
        menu.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay, True)
        menu.picked.connect(self._on_picked)
        menu.closed.connect(self._on_menu_closed)
        self._menu = menu
        chip = self.row.mode_chip
        chip.set_open(True)
        menu.move(chip.mapToGlobal(QPoint(0, chip.height() + tokens.BarMetric.MENU_OFFSET)))
        menu.show()

    def _on_picked(self, value: str) -> None:
        self._close_menu()
        self.set_mode(value)

    def _on_menu_closed(self) -> None:
        # A popup also closes itself -- a click elsewhere, Escape -- and the
        # chip has to stop showing it as open when it does. When that click
        # was on the chip, the press is still on its way here, which is what
        # the guard is for.
        self._menu = None
        self._menu_guard.note_closed()
        self.row.mode_chip.set_open(False)

    def _close_menu(self) -> bool:
        if self._menu is None:
            return False
        menu, self._menu = self._menu, None
        menu.close()
        self.row.mode_chip.set_open(False)
        return True

    # -- what the row shows ----------------------------------------------

    def _on_control_hovered(self, control: QWidget, hovered: bool) -> None:
        """Borrow the hint pill to say what a control does.

        The pill is the row's one line of prose, and the mode's next step
        is not urgent while the pointer is on something else. It speaks
        instead of Qt's tooltip (`_Surface.explained_by_pill`).
        """
        if hovered:
            self._explaining = control
        elif self._explaining is control:
            self._explaining = None
        self._refresh()

    def _refresh(self) -> None:
        self._pieces.show(self._choices, self._explaining)
        self._layout()

    # -- geometry --------------------------------------------------------

    def set_screen(self, screen_rect: QRectF, origin: QPoint) -> None:
        """`screen_rect` is the monitor to hang from, in absolute logical
        coordinates, already less whatever the desktop reserves on it;
        `origin` is the host window's top-left in the same space. A negative
        origin is ordinary -- a monitor left of or above the primary.
        """
        self._screen_rect, self._origin = QRectF(screen_rect), QPoint(origin)
        self._layout()

    def _layout(self) -> None:
        if self._screen_rect is None:
            return
        # Window-local logical: the monitor's absolute rect less the host
        # window's absolute origin.
        local = self._screen_rect.translated(-self._origin.x(), -self._origin.y())
        self._pieces.place(local, choosing=self._phase == "choosing")

    def hide_all(self) -> None:
        self._close_menu()
        self._pieces.hide()
