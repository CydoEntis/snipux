"""The chooser: the top bar, its dropdown and who has the letter keys."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSizeF, Qt, Signal
from PySide6.QtWidgets import QWidget

from snipux.design import tokens
from snipux.i18n import tr
from snipux.rail import MenuHost, motion

from . import placement
from .capturemenu import CaptureMenu
from .choices import Choices
from .destinations import is_destination
from .modes import mode_for_key

from .topbar import ChooserRow


_KIND_KEYS = {"S": "stills", "R": "record"}


_SHORTCUT_MODIFIERS = (
    Qt.KeyboardModifier.ControlModifier
    | Qt.KeyboardModifier.AltModifier
    | Qt.KeyboardModifier.MetaModifier
)

class Chooser(QWidget):
    """The top bar and its phases.

    The bar stays up for as long as the host has it up (`set_screen` until
    `hide_all`); the phase says whose the letter keys are. **choosing**: the
    bar's, with nothing selected or its menu asked for. **collapsed**: the
    rail's, once a selection exists. `OverlayWindow` moves between them
    (`collapse`, `reopen`), because only it knows when a selection exists;
    picking a mode never changes the phase, because picking a mode does not
    arm it.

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
    # A pick from the dropdown's Then column: "instant", "annotate" or
    # "review". The host turns it into a destination, which it alone can
    # because "annotate" depends on Settings.
    stepPicked = Signal(str)
    delayChanged = Signal(str)
    reuseLastRegionChanged = Signal(bool)
    hideSensitiveChanged = Signal(bool)
    # A side of the switch was asked for. It flips this chooser's own kind
    # unless a host takes it over (`hand_kind_picks_to`).
    kindPicked = Signal(str)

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
        self.row.kind_switch.picked.connect(self.kindPicked)
        self.kindPicked.connect(self.set_kind)
        self.row.area.clicked.connect(self._toggle_menu)
        self.row.hide_button.clicked.connect(self._on_hide_button_clicked)
        self.row.close_button.clicked.connect(self._on_close_clicked)
        self._screen_rect = screen_rect
        self._origin = origin or QPoint(0, 0)
        self._keep_clear: tuple[QRectF, QRectF] = (QRectF(), QRectF())
        self._shown = screen_rect is not None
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
    def folded(self) -> bool:
        """Put away for a selection, as opposed to hidden altogether, as it
        is during a drag."""
        return self._shown and self._phase == "collapsed"

    @property
    def glyph(self) -> str:
        return self._choices.glyph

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
        self._sync_hide_button()

    def set_hide_sensitive_available(self, available: bool, reason: str = "") -> None:
        """Say whether this machine can read text out of a capture. Greyed
        with a reason rather than hidden, so a missing feature is not taken
        for a broken one."""
        self._choices.hide_sensitive_reason = None if available else reason
        self._sync_hide_button()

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
        self._refresh()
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

    def hand_kind_picks_to(self, slot) -> None:
        """A host with a selection to keep decides what a pick does."""
        self.kindPicked.disconnect(self.set_kind)
        self.kindPicked.connect(slot)

    def collapse(self) -> None:
        """The letters are the rail's. The overlay's call, once a selection
        exists."""
        self._close_menu()
        self._phase = "collapsed"
        self._layout()

    def reopen(self) -> None:
        """The letters are the bar's again, with every choice as it was."""
        self._phase = "choosing"
        self._layout()

    def open_menu(self) -> None:
        """The dropdown from the keyboard, over a selection."""
        self.reopen()
        if self.menu is None:
            self._toggle_menu()

    # -- keyboard --------------------------------------------------------

    def handle_key(
        self, key: int, text: str, modifiers=Qt.KeyboardModifier.NoModifier
    ) -> bool:
        """Returns True if the key was the chooser's.

        S and R for the switch, the mode letters, Space to open the dropdown
        over a selection, and Escape -- which closes the menu when one is open
        and otherwise cancels the snip.
        """
        if key == Qt.Key.Key_Escape:
            if not self._close_menu():
                self.cancelled.emit()
            return True
        if key == Qt.Key.Key_Space and self._phase == "collapsed":
            self.open_menu()
            return True
        # Ctrl, Alt or Meta is a shortcut for something else (Ctrl+C copies),
        # never a mode letter.
        if modifiers & _SHORTCUT_MODIFIERS:
            return False
        letter = (text or "").upper()
        shifted = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        if not shifted and letter in _KIND_KEYS:
            self._close_menu()
            self.kindPicked.emit(_KIND_KEYS[letter])
            return True
        mode = mode_for_key(letter, shifted)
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
        menu.stepPicked.connect(self._on_step_picked)
        self._menu = menu
        self._popups.open(menu, self.row.area, side="down", align="center")

    def close_menu(self) -> bool:
        """Close the dropdown, and say whether it was open."""
        return self._close_menu()

    def _close_menu(self) -> bool:
        return self.menu is not None and self._popups.close()

    def _on_mode_picked(self, mode: str) -> None:
        self._close_menu()
        self.set_mode(mode)

    def _on_step_picked(self, step: str) -> None:
        self._close_menu()
        self.stepPicked.emit(step)

    def _on_hide_toggled(self, on: bool) -> None:
        self._choices.hide_sensitive = on
        self._sync_hide_button()
        self.hideSensitiveChanged.emit(on)

    def _on_hide_button_clicked(self) -> None:
        self._on_hide_toggled(not self._choices.hide_sensitive)

    def _sync_hide_button(self) -> None:
        choices = self._choices
        # A recording cannot black anything out yet, so the button says so.
        reason = choices.hide_sensitive_reason
        if choices.kind == "record":
            reason = tr("Screenshots only")
        self.row.show_hide_sensitive(
            choices.hide_sensitive, tokens.HIDE_SENSITIVE_HINT[choices.hide_sensitive], reason,
        )

    def _on_close_clicked(self) -> None:
        self.cancelled.emit()

    # -- what the bar shows, and where -----------------------------------

    def _refresh(self) -> None:
        choices = self._choices
        self.row.show_choices(
            choices.kind, choices.glyph, choices.mode, choices.delay,
            instant=choices.kind == "stills" and choices.after == "instant",
        )
        self._sync_hide_button()
        self._layout()

    def set_screen(
        self, screen_rect: QRectF, origin: QPoint,
        selection: QRectF | None = None, rail: QRectF | None = None,
    ) -> None:
        """Show the bar on `screen_rect`, the monitor to be on, in absolute
        logical coordinates, already less whatever the desktop reserves on it;
        `origin` is the host window's top-left in the same space. A negative
        origin is ordinary -- a monitor left of or above the primary.

        `selection` and `rail`, in the host's own coordinates, are what the
        bar should not cover.
        """
        self._screen_rect, self._origin = QRectF(screen_rect), QPoint(origin)
        self._keep_clear = (selection or QRectF(), rail or QRectF())
        self._shown = True
        self._layout()

    def _layout(self) -> None:
        if self._screen_rect is None or not self._shown:
            return
        # Window-local logical: the monitor's absolute rect less the host
        # window's absolute origin.
        local = self._screen_rect.translated(-self._origin.x(), -self._origin.y())
        if self._phase == "collapsed":
            self.row.hide()
            return
        position = placement.top_left(local, self.row.size(), *self._keep_clear)
        arriving = self.row.isHidden()
        if position.y() != self.row.y():
            # To the other edge: a menu would be left behind.
            self._close_menu()
        self.row.move(position)
        self.row.show()
        if arriving:
            self.row.raise_()
            motion.appear(self.row, motion.DROP)

    def hide_all(self) -> None:
        self._close_menu()
        self._shown = False
        self.row.hide()
