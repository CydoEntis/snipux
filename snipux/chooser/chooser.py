"""The chooser: the top bar, its dropdown and their two phases."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSizeF, Qt, Signal
from PySide6.QtWidgets import QWidget

from snipux.design import tokens
from snipux.rail import MenuHost, motion

from .capturemenu import CaptureMenu
from .choices import Choices
from .destinations import is_destination
from .topbar import ChooserRow

# Between the monitor's top edge and the bar.
TOP_MARGIN = 16


class Chooser(QWidget):
    """The top bar and its phases.

    Two phases. **choosing**: the bar is up. **collapsed**: it is away, once
    a selection exists. `OverlayWindow` moves between them (`collapse`,
    `reopen`), because only it knows when a selection exists; picking a mode
    never changes the phase, because picking a mode does not arm it.

    Everything positions against `set_screen`'s rect, the monitor the
    overlay hands over -- never the virtual desktop, which on a staggered
    desk puts the bar in a gap between screens.

    The dropdown needs a parent to open in. It goes through the parent's
    `popups`, so one menu is open at a time.
    """

    modeChosen = Signal(str)
    fireImmediately = Signal(str)
    cancelled = Signal()
    kindChanged = Signal(str)
    afterChanged = Signal(str)
    delayChanged = Signal(str)
    reuseLastRegionChanged = Signal(bool)
    hideSensitiveChanged = Signal(bool)

    def __init__(self, parent=None, *, screen_rect: QRectF | None = None, origin=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._choices = Choices()
        self._phase = "choosing"
        self._menu: CaptureMenu | None = None
        self._popups = getattr(parent, "popups", None)
        if self._popups is None and parent is not None:
            self._popups = MenuHost(parent)
        self.row = ChooserRow(parent)
        self.row.kind_switch.picked.connect(self.set_kind)
        self.row.area.clicked.connect(self._toggle_menu)
        self.row.close_button.clicked.connect(self._on_close_clicked)
        self._screen_rect = screen_rect
        self._origin = origin or QPoint(0, 0)
        self._refresh()

    # -- state -----------------------------------------------------------

    @property
    def record_cursor(self) -> bool:
        """Whether the pointer will be filmed."""
        return self._choices.record_cursor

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
        return self._choices.hide_sensitive

    @property
    def hide_sensitive_available(self) -> bool:
        return self._choices.hide_sensitive_reason is None

    @property
    def menu(self) -> CaptureMenu | None:
        """The capture dropdown while it is open."""
        if self._popups is None or self._menu is None:
            return None
        return self._menu if self._popups.current is self._menu else None

    def set_mode(self, mode: str, *, announce: bool = True) -> None:
        """Adopt `mode`, and by default announce it. Never arms it.

        Announcing is how the overlay hears a pick: `fireImmediately` for a
        mode with nothing left to aim at, `modeChosen` for the rest. Neither
        collapses the bar. It stays up until the user drags or clicks a
        window, and the overlay collapses it once a selection exists.

        `announce=False` adopts a value another surface already acted on
        without sending it straight back.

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

    def set_active_window_available(
        self, available: bool, reason: str = tokens.ACTIVE_WINDOW_UNAVAILABLE
    ) -> None:
        """Say whether Active window has a window to take, and if not, why.
        Only the caller knows which reason is true: the platform cannot name
        a focused window at all, or it can and found nothing.
        """
        self._choices.active_window_reason = None if available else reason

    def set_scroll_available(self, available: bool, reason: str = "") -> None:
        """Say whether a scrolling screenshot can be taken here, or why not."""
        self._choices.scroll_reason = None if available else reason

    def set_monitor_count(self, count: int) -> None:
        """Say how many monitors the host window covers, which decides
        whether a monitor mode fires on the pick."""
        self._choices.monitor_count = max(1, int(count))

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
        toggle meaning "open on the last region". Picking the mode is that
        same choice now, so someone who had it on still opens on their
        region, and picking another mode turns it off.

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
        self._choices.hide_sensitive = bool(on)

    def set_hide_sensitive_available(self, available: bool, reason: str = "") -> None:
        """Say whether this machine can read text out of a capture. Greyed
        with a reason rather than hidden, so a missing feature is not taken
        for a broken one."""
        self._choices.hide_sensitive_reason = None if available else reason

    def set_record_cursor(self, on: bool) -> None:
        """Seed whether the pointer is filmed. The record rail has the
        switch."""
        self._choices.record_cursor = bool(on)

    def set_record_after_default(self, after: str) -> None:
        """Seed what the record side opens on, from Settings. Applied on the
        next switch to the record side, or now if already on it."""
        if not is_destination("record", after):
            return
        self._choices.record_after_default = after
        if self.kind == "record":
            self._choices.after = after

    def set_after(self, after: str) -> None:
        """Adopt `after` as this snip's destination. Emits `afterChanged` on
        a real change only."""
        if after == self.after:
            return
        self._choices.after = after
        self.afterChanged.emit(after)

    def set_delay(self, delay: str) -> None:
        """Adopt `delay` as the countdown before this snip's grab.

        Emits `delayChanged` on a real change only. Without the signal the
        delay was a value nothing downstream ever read (#73). The guard is
        what lets the overlay seed this back without the change bouncing
        between the two.
        """
        if self._choices.set_delay(delay):
            self._refresh()
            self.delayChanged.emit(delay)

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

        Emits `kindChanged` on every real flip, and `delayChanged` first
        when the flip changes the delay: the record side has none.
        """
        if kind not in ("stills", "record") or kind == self.kind:
            return
        self._close_menu()
        delay = self.delay
        self._choices.flip_to(kind)
        self._refresh()
        if self.delay != delay:
            self.delayChanged.emit(self.delay)
        self.kindChanged.emit(kind)

    def collapse(self) -> None:
        """Away. The overlay's call, once a selection exists."""
        self._close_menu()
        self._phase = "collapsed"
        self._layout()

    def reopen(self) -> None:
        """Back, with every choice as it was."""
        self._phase = "choosing"
        self._layout()

    # -- keyboard --------------------------------------------------------

    def handle_key(
        self, key: int, text: str, modifiers=Qt.KeyboardModifier.NoModifier
    ) -> bool:
        """Returns True if the key was the chooser's.

        The mode letters, Shift+R for Last region, Space to bring the bar
        back, and Escape -- which closes the menu when one is open and
        otherwise cancels the snip.
        """
        if key == Qt.Key.Key_Escape:
            if not self._close_menu():
                self.cancelled.emit()
            return True
        if key == Qt.Key.Key_Space and self._phase == "collapsed":
            self.reopen()
            return True
        letter = (text or "").upper()
        shifted = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        if letter == "R" and shifted:
            mode = tokens.LAST_REGION_MODE
        else:
            mode = tokens.MODE_KEYS.get(letter)
        if mode is None:
            return False
        self._close_menu()
        self.set_mode(mode)
        return True

    # -- the dropdown ----------------------------------------------------

    def _toggle_menu(self) -> None:
        if self._close_menu() or self._popups is None:
            return
        if self._menu is not None:
            self._menu.deleteLater()
        menu = CaptureMenu(self._choices)
        menu.modePicked.connect(self._on_mode_picked)
        menu.delayPicked.connect(self.set_delay)
        menu.afterPicked.connect(self.set_after)
        menu.hideToggled.connect(self._on_hide_toggled)
        self._menu = menu
        self._popups.open(menu, self.row.area, side="down")

    def _close_menu(self) -> bool:
        return self.menu is not None and self._popups.close()

    def _on_mode_picked(self, mode: str) -> None:
        self._close_menu()
        self.set_mode(mode)

    def _on_hide_toggled(self, on: bool) -> None:
        self._choices.hide_sensitive = on
        self.hideSensitiveChanged.emit(on)

    def _on_close_clicked(self) -> None:
        self.cancelled.emit()

    # -- what the bar shows, and where -----------------------------------

    def _refresh(self) -> None:
        choices = self._choices
        self.row.show_choices(choices.kind, choices.glyph, choices.mode, choices.delay)
        self._layout()

    def set_screen(self, screen_rect: QRectF, origin: QPoint) -> None:
        """`screen_rect` is the monitor to be on, in absolute logical
        coordinates, already less whatever the desktop reserves on it;
        `origin` is the host window's top-left in the same space. A negative
        origin is ordinary -- a monitor left of or above the primary.
        """
        self._screen_rect, self._origin = QRectF(screen_rect), QPoint(origin)
        self._layout()

    def _layout(self) -> None:
        if self._screen_rect is None:
            return
        if self._phase != "choosing":
            if not self.row.isHidden():
                motion.vanish(self.row, motion.DROP)
            return
        # Window-local logical: the monitor's absolute rect less the host
        # window's absolute origin.
        local = self._screen_rect.translated(-self._origin.x(), -self._origin.y())
        self.row.move(
            round(local.center().x() - self.row.width() / 2), round(local.y() + TOP_MARGIN)
        )
        arriving = self.row.isHidden()
        self.row.show()
        self.row.raise_()
        if arriving:
            motion.appear(self.row, motion.DROP)

    def hide_all(self) -> None:
        self._close_menu()
        self.row.hide()
