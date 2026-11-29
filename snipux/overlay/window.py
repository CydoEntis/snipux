"""The frozen-frame overlay: one window over the whole desktop, where a
snip is selected, re-framed and annotated in place.

Per CLAUDE.md's one architectural rule, the compositor is only ever asked
for pixels once (in `capture.py`). Everything here is ordinary painting and
mouse/key handling on the `Frame` that grab already produced — no code path
in this module asks for a fresh screen read while the user is dragging.

`OverlayWindow` keeps its selection and marks in its own window
coordinates, and converts to absolute logical virtual-desktop coordinates
(the space `Frame` and `GeometryProvider` use) only at the edges -- see
`desk.to_absolute` and `absolute_selection`.

This module is the window: what the selection is, what a press or a key
means, what gets painted and in what order. What it builds and what it
asks live beside it, and none of them imports this module back:

  toolbar.py         the floating bar, its buttons and the tool hint strip
  popovers.py        the style popover, capture-mode popover, family menus
  watermark.py       the watermark's choice, Settings content and menu
  overlaychrome.py   the hint HUD, toast, close button, delay countdown
  selectionframe.py  where handles, brackets and the chips are (geometry)
  inklayers.py       the cached layers of frame and ink, and mark bounds
  loupe.py           what the eyedropper magnifies and where its box goes
  sensitivecheck.py  one Hide sensitive read: record, worker, rects to cover
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QImage, QMouseEvent, QPainter, QScreen
from PyQt6.QtWidgets import QLineEdit, QSlider, QWidget

from snipux import design, platform, setup_desktop
from snipux.capture import BackendRegistry, Frame
from snipux.chooser import Chooser
from snipux.overlay.hiding import Hiding
from snipux.overlay.ink import Ink
from snipux.overlay.inkpainting import InkPainter
from snipux.overlay.pickpainting import PickPainter
from snipux.overlay.armedrecording import ArmedRecording
from snipux.overlay.barmenus import BarMenus
from snipux.overlay.chips import Chips
from snipux.overlay.chromefade import ChromeFade
from snipux.overlay.delayedcapture import DelayedCapture
from snipux.overlay.delivery import Delivery
from snipux.overlay.desk import Desk
from snipux.overlay.destinations import Destinations
from snipux.overlay.eyedropper import Eyedropper
from snipux.overlay.toolhint import ToolHint
from snipux.overlay.tools import Tools
from snipux.overlay.watermarking import Watermarking
from snipux.overlay.providers import GeometryProvider
from snipux.popovers import _STEP_KEY_CODES
from snipux.overlay.lastregion import LastRegion
from snipux.overlay.notices import Notices
from snipux.overlay.picking import Picking
from snipux.overlay.placement import Placement
from snipux.overlay.pointer import Pointer
from snipux.overlay.reframing import NUDGE_KEY_DELTAS, Reframing
from snipux.overlay.regiondrag import RegionDrag
from snipux.overlay.selection import Selection
from snipux.overlay.selectionpainting import SelectionPainter
from snipux.toolbar import FloatingBar



class OverlayWindow(QWidget):
    """The overlay redesign's shell: one frameless window spanning the whole
    virtual desktop, per docs/design/overlay-redesign.md.

    Per the spec's state table (`sel: QRect # window coords`) its selection,
    and every mark in `ink.marks`, is kept in window coordinates: local to this
    widget's own top-left, not the virtual desktop's. `frame` is expected to
    be a single capture already spanning every monitor -- what
    `BackendRegistry.capture()` returns -- not a per-monitor crop.

    Per CLAUDE.md's one architectural rule, the compositor is asked for
    pixels exactly once, upstream in `capture.py`; the frame handed in here
    is already frozen, and the spec's own deviation note applies: this never
    uses `QScreen.grabWindow(0)`, which returns black on Wayland.

    Three constraints a maintainer must keep intact:

    - Ink stays in window coordinates. `ink.marks` are stored and painted in
      this widget's own coordinate space, clipped to the selection, per the
      spec's "Ink lives in screen coordinates" -- so re-framing the
      selection moves the clip over marks that never move themselves.
    - The scrim is painted, not stacked. `_paint_scrim` fills the dimmed
      veil directly in this widget's own `paintEvent`, never as a
      translucent child widget layered over the window -- a full-window
      child would sit above the ink layer in z-order and eat its mouse
      events. A single even-odd fill dims the window and punches the
      selection out in one call, so there's
      no separate "dim then punch a hole" step that could disagree with
      itself at the edge.
    - Chrome must never reach the export. `rendered_image()` flattens
      `ink.marks` onto the selection's crop of the frozen frame; it never
      touches `bar`, `tools.style_popover`, `notices.toast`, `notices.hud`, `menus.capture`,
      `menus.families`, `watermark.menu`, `notices.close_button` or any other
      widget painted over the overlay, so none of that chrome can ever leak
      into a copy or a save. The watermark's preview is the one thing laid
      over the ink that is not chrome: `rendered_image` stamps the very
      mark the preview shows (`watermark.mark`).

    Everything else here is chrome and mode-handling built around those
    three constraints. `FloatingBar` (`bar`) is the real child widget
    driving undo/redo/clear/copy/save and the active tool; `StylePopover`
    opens over its style dot for whichever tool is active, unless that tool
    has nothing to style. A press
    that misses every resize handle and lands inside the selection starts a
    stroke (`ink.start_stroke`), drag extends it, and release commits it as a
    mark -- drawn in the active tool's own style from `tools.styles` -- through
    the same undo/redo/clear history every
    other mutation of `ink.marks` goes through (`_MarkAction`, folding `add`,
    `erase` and `clear` into one stack so any of them can be undone and
    redone in the order they happened). `CaptureModePopover` picks among
    Region/Window/Full screen/Browser; whichever one produces a selection
    hands it to `set_selection` the same way a plain drag does, so nothing
    downstream needs to know how a selection was produced, and an optional
    countdown delay re-grabs through the same `BackendRegistry` and
    re-opens over the fresh frame in place rather than building a second
    `OverlayWindow`. The two `FamilyMenu`s (`menus.families`) open from the
    bar's notched slots. `keyPressEvent` wires tool-letter shortcuts from
    `tokens.SHORTCUTS` and the redaction family's key, Ctrl+Z/Ctrl+Shift+Z
    for undo/redo, Enter to
    copy-and-dismiss, 1-7, [, ] and D for the active tool's style
    (`StylePopover.handle_key`), `?` to reveal the hint HUD, arrow keys to
    nudge the selection one logical pixel at a time (ten with Shift, and
    resizing instead of moving with Alt -- `reframing.nudge`), and the
    two-stage Esc
    (`_handle_escape`) the spec leaves for us to decide -- all of it
    suppressed while a slider or a text-editing widget has focus
    (`_shortcuts_suppressed`). `notices.close_button` (SNX-80) is Esc's visible
    counterpart: a fixed-corner control that discards any ink and closes in
    a single click, shown for as long as this window is regardless of
    `selection.rect`, active tool or ink state -- unlike `bar` and the chips,
    which only exist once a selection does.
    """

    def __init__(
        self,
        frame: Frame,
        parent=None,
        # SNX-65: off by default -- see the "Top hint HUD" comment block
        # above `HintHUD` for why. Still a constructor arg, not a deleted
        # one, so a caller (or a test) that wants the banner from the very
        # first frame still can.
        hints_enabled: bool = False,
        geometry_provider: GeometryProvider | None = None,
        monitor_geometries: list[QRectF] | None = None,
        registry: BackendRegistry | None = None,
        on_dismissed: Callable[[], None] | None = None,
        on_captured: "Callable[[QImage, Path | None], None] | None" = None,
        on_pin_requested: "Callable[[QImage, QRect], None] | None" = None,
        on_recording_requested: "Callable[[QRectF | None, str, str], bool | None] | None" = None,
        on_recording_start: "Callable[[], None] | None" = None,
        on_recording_reframed: "Callable[[QRectF], None] | None" = None,
        interaction_gate: "Callable[[OverlayWindow, bool], bool] | None" = None,
        session_key_target: "Callable[[], OverlayWindow] | None" = None,
        on_session_hide: "Callable[[OverlayWindow], None] | None" = None,
        on_session_restore: "Callable[[OverlayWindow, Frame | None], Frame | None] | None" = None,
    ):
        super().__init__(parent)
        self.desk = Desk(frame, monitor_geometries)
        self.selection = Selection()
        self.hiding = Hiding(self)
        self.delayed = DelayedCapture(self, registry)
        self.recording = ArmedRecording(
            self, on_recording_requested, on_recording_start, on_recording_reframed
        )
        self.delivery = Delivery(self, on_captured, on_pin_requested)
        self.destinations = Destinations(self)
        self.reframing = Reframing(self)
        self.region_drag = RegionDrag(self)
        self.pointer = Pointer(self)
        self.placement = Placement(self)
        self.last_region = LastRegion(self)
        self.picking = Picking(self, geometry_provider)
        self.ink = Ink(self)
        self.eyedropper = Eyedropper(self)
        self.ink_painter = InkPainter(self)
        self.selection_painter = SelectionPainter(self)
        self.chips = Chips(self)
        self.pick_painter = PickPainter(self)
        # The window itself can take keyboard focus -- the buttons over it
        # cannot (see _CloseButton) -- so a label the text tool hides hands
        # focus back here. Hiding a focused field is what commits it
        # (`editingFinished`), and with nowhere to hand focus on to, it
        # stayed focused and a callout's body was never committed. Tab
        # focus, not strong: a click must not take focus from a field in
        # the middle of the press that places the next label.
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        # A multi-output Wayland session owns one stationary OverlayWindow
        # per output. The gate makes those windows one interaction session:
        # entering another output adopts the uncommitted chooser state,
        # while a committed selection leaves every other surface inert.
        self._interaction_gate = interaction_gate
        # Which of those windows a key press is for -- see `keyPressEvent`.
        self._session_key_target = session_key_target
        self._session_active = True
        self._on_session_hide = on_session_hide
        self._on_session_restore = on_session_restore
        # Called once from closeEvent. In a multi-output Wayland group the
        # hook closes every stationary peer surface, so Escape or capture
        # on any output ends one session rather than leaving frozen windows
        # behind. A single-window session receives the caller's hook as-is.
        self._on_dismissed = on_dismissed

        # The rest is built in the order below, and the order matters: each
        # step's own comments say what it needs to exist before it. The
        # steps are methods only so that this reads as a list; none is
        # called from anywhere else.
        self._configure_window(frame)
        self._init_interaction_state()
        self._build_bar()
        self.tools = Tools(self)
        self.tool_hint = ToolHint(self)
        self._build_chooser()
        self.menus = BarMenus(self)
        self.watermark = Watermarking(self)
        self._connect_capture_controls()
        self._wire_bar()

        self._build_notices_and_close_button(hints_enabled)
        self.notices.place()

        # Last, once every piece of chrome above exists to react to it: the
        # overlay opens on the previous snip's rectangle when the
        # preference asks for it. Region is the mode a fresh overlay starts
        # in (`tokens.CAPTURE_MODES[0]`), so this is that mode's opening
        # state rather than a separate step -- and it is a no-op for
        # everyone who has left the preference off.
        #
        # `_sync_bar_visibility` is gated on `self.isVisible()`, which is
        # still false here, so the bar catches up in `showEvent` -- which
        # already handles exactly this case for the same reason.
        self.last_region.preselect()

    def _configure_window(self, frame: Frame) -> None:
        """`__init__`, step one: window flags, opaque painting, and a geometry
        pinned to `frame`'s span of the virtual desktop.
        """
        # Deliberately NOT X11BypassWindowManagerHint, tempting though it
        # is: an override-redirect window is not the window manager's to
        # stage, so it would skip Mutter's scale-up-on-map animation --
        # which over a frozen desktop reads as a page expanding across the
        # area being captured. Measured, though, such a window never becomes
        # `_NET_ACTIVE_WINDOW`: the WM hands focus to something else, and
        # this window lives on keyboard input. A cosmetic animation is worth
        # far less than Esc, Enter and every tool letter working.
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        # Asked here, before the native window exists, because a window type
        # is read when that window is created. Where the platform can map this
        # window without the compositor's opening animation, `show_on_screen`
        # has nothing to wait out.
        self._map_animation_skipped = platform.current.skip_map_animation(self)
        # Every pixel of this window is the frozen frame, so Qt must not
        # fill it with the palette's background first. That fill is what
        # flashed: the window maps, gets one frame of flat colour, and only
        # then gets its first paintEvent -- read as the screen blinking
        # before the snip rather than the capture simply appearing. Telling
        # Qt the paint is opaque and there is no system background to draw
        # means the first thing ever shown is the desktop itself.
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        # The frame's own logical origin/size *is* the virtual desktop's
        # bounds -- a full capture already spans every monitor, so no union
        # of screen geometries needs computing here.
        self.setGeometry(
            round(frame.logical_origin.x()),
            round(frame.logical_origin.y()),
            round(frame.logical_size.width()),
            round(frame.logical_size.height()),
        )
        # Pinned, or the window manager takes the geometry above as a
        # suggestion and shrinks this window to one monitor's work area.
        # GNOME/Mutter does exactly that to an ordinary managed window:
        # a 6400x1440 request came back as 2560x1337+1920+32, the centre
        # monitor minus the top bar. That is not a cosmetic difference --
        # `paintEvent` draws the frozen frame with
        # `drawImage(QRectF(self.rect()), ...)`, so the whole virtual
        # desktop was then squeezed into whatever the WM allowed, and every
        # coordinate the user dragged in was scaled by the same factor
        # (2.5x horizontally on that layout). The overlay showed all three
        # monitors crushed onto one, and selections came out the wrong size.
        #
        # setFixedSize (min == max size hints), not
        # X11BypassWindowManagerHint: both hold the geometry, but bypassing
        # the WM makes this an override-redirect window that never gets
        # focus from it, and this window lives on keyboard input -- Esc,
        # Enter, Ctrl+Z, every tool letter. Staying managed keeps those
        # working. Wayland is unaffected either way: there
        # `show_on_screen` fullscreens one surface per output instead, and
        # a compositor sizes those itself.
        self.setFixedSize(
            round(frame.logical_size.width()),
            round(frame.logical_size.height()),
        )
        # Needed for the handle cursors below to update on a plain hover,
        # not just while a button is held.
        self.setMouseTracking(True)

    def _init_interaction_state(self) -> None:
        """`__init__`, step two: everything this window tracks about the
        selection, the pointer, the picking modes, drags, ink and the tools
        -- all at rest. No chrome yet.
        """
        # Whether `_sync_chooser_visibility` last saw a selection, so the
        # row collapses to its tab once, as one appears, rather than on every
        # sync -- which would undo the tab or Space reopening it.
        self._chooser_had_selection = False

    def _build_bar(self) -> None:
        """`__init__`, step three: the floating bar, hidden, and what each of
        its signals does.
        """
        # The floating bar (SNX-40): a real child widget, positioned under
        # the selection by `_sync_bar` below rather than drawn in this
        # class's own paintEvent. Starts hidden -- shown only once this
        # window itself is shown (see showEvent/hideEvent) so a caller that
        # never shows the window (most of this file's own tests, which grab()
        # an unshown widget to sample pixels) never has the bar painted over
        # whatever they're sampling.
        self.bar = FloatingBar(self)
        self.bar.hide()

    def _wire_bar(self) -> None:
        # Bound methods, never lambdas: one holding this window, kept by a
        # bar this window owns, is a cycle Python cannot see into, and the
        # window -- frozen frame and all -- would never be freed.
        bar = self.bar
        bar.undoRequested.connect(self.ink.undo)
        bar.redoRequested.connect(self.ink.redo)
        bar.clearRequested.connect(self.ink.clear)
        bar.copyRequested.connect(self.delivery.copy_and_close)
        bar.saveRequested.connect(self.delivery.save_and_close)
        bar.openRequested.connect(self.delivery.open_and_close)
        bar.pinRequested.connect(self.delivery.pin_and_close)
        bar.destinationMenuRequested.connect(self.destinations.open_menu)
        bar.toolSelected.connect(self.tools.on_selected)
        bar.toolPicked.connect(self.menus.on_tool_picked)
        bar.familyMenuRequested.connect(self.menus.toggle_family)
        bar.styleRequested.connect(self.tools.toggle_style)
        bar.captureChipClicked.connect(self.menus.toggle_capture)
        bar.toolHovered.connect(self.tool_hint.preview_tool)
        bar.controlHovered.connect(self.tool_hint.preview_control)
        bar.toolUnhovered.connect(self.tool_hint.sync)
        # #50: the bar can be dragged, and where it was dragged to when a
        # selection left it no room is where it goes the next time one does.
        bar.set_remembered_position(setup_desktop.load_bar_position())
        bar.dragStarted.connect(self.menus.on_bar_drag_started)
        bar.dragMoved.connect(self._on_bar_dragged)
        bar.positionRemembered.connect(self._remember_bar_position)

    def _build_chooser(self) -> None:
        """`__init__`, step five: the pre-snip chooser, seeded from what is
        stored and from what this desktop can do. The order of seeding and
        connecting inside is deliberate; see the comments.
        """
        # The pre-snip chooser: what to capture, and what should happen to
        # it. Shown while there is no selection, which is exactly when the
        # floating bar is not -- the two never share the screen. See
        # `CaptureChooser` for why this exists at all.
        # The handoff's own surface -- see snipux/chooser.py and
        # docs/design/handoff-chooser.md. It owns mode, destination and
        # delay; this window owns everything downstream of them.
        self.chooser = Chooser(self)
        self.chooser.modeChosen.connect(self._on_chooser_mode)
        self.chooser.fireImmediately.connect(self._on_chooser_immediate)
        self.chooser.cancelled.connect(self._cancel)
        self.chooser.set_after(setup_desktop.load_after_capture())
        self.chooser.set_record_after_default(setup_desktop.load_recording_after())
        # Connected *after* the two seeds above, not before: seeding is this
        # window adopting what is already stored, and a connection made
        # first would answer it by writing the same value straight back.
        # Only a real change from here on is the user choosing something.
        self.chooser.afterChanged.connect(self._remember_destination)
        # The row can change the destination while the bar is up now -- it
        # reopens over a selection -- so the split button's face follows.
        # A bound method, never a lambda: PyQt holds a lambda slot as long as
        # its sender lives, and one closing over this window keeps every
        # closed overlay alive, and on screen, for the rest of the process.
        self.chooser.afterChanged.connect(self._on_chooser_after_changed)
        self.chooser.set_browser_available(self.picking.browser_tab is not None)
        self.chooser.set_active_window_available(
            self.picking.active_window is not None,
            design.tokens.ACTIVE_WINDOW_UNAVAILABLE
            if self.picking.provider.is_available()
            else design.tokens.ACTIVE_WINDOW_UNSUPPORTED,
        )
        # Whether Full screen fires on the pick or arms (#53): the monitors
        # this window covers, which on Wayland with several is only the
        # interactive one -- the others cannot be offered from here.
        self.chooser.set_monitor_count(len(self.desk.monitors))
        # Hide sensitive: seeded and persisted the way the reuse toggle is,
        # and greyed on a machine that cannot read text out of an image.
        self.chooser.set_hide_sensitive(setup_desktop.load_hide_sensitive())
        self.chooser.set_hide_sensitive_available(
            platform.current.recognizes_text(),
            platform.current.text_recognition_unavailable_reason(),
        )
        self.chooser.hideSensitiveChanged.connect(setup_desktop.save_hide_sensitive)
        self.chooser.hideSensitiveChanged.connect(self.hiding.on_switched)
        # The record side's own flag, seeded and persisted identically: the
        # stored value is the one Settings edits, so the row and Settings can
        # never disagree about it. Greyed with its reason where the platform
        # cannot honour it -- Windows records whatever QScreenCapture shows,
        # which is why the Settings switch there had no effect at all.
        self.chooser.set_record_cursor(setup_desktop.load_recording_draw_cursor())
        self.chooser.set_record_cursor_available(
            platform.current.records_cursor(),
            platform.current.cursor_toggle_unavailable_reason(),
        )
        self.chooser.recordCursorChanged.connect(
            setup_desktop.save_recording_draw_cursor
        )
        # `kind` (the stills/record switch) is deliberately not remembered:
        # every snip opens on stills, and recording is chosen on purpose or
        # not at all. It used to persist, and the cost of that was a snip
        # that started filming because the session before had been a
        # recording (bars/divergences.md 25). The chooser's own default is
        # `tokens.KIND_DEFAULT`, so there is nothing to set here.
        # Not remembered, but acted on: the switch is on a row that reopens
        # over a selection.
        self.chooser.kindChanged.connect(self._on_chooser_kind_changed)
        # Last region is a mode (#66). What it would restore is worked out
        # against this frame. The stored reuse-last-region preference was a
        # toggle meaning "open on the last region", and is now that mode
        # chosen: seeded after the kind, because opening on a rectangle is
        # stills-only, and written whenever a pick moves onto or off it.
        self.last_region.seed()
        self.chooser.set_reuse_last_region(setup_desktop.load_reuse_last_region())
        self.chooser.reuseLastRegionChanged.connect(setup_desktop.save_reuse_last_region)
        self.chooser.hide_all()

    def _connect_capture_controls(self) -> None:
        self.menus.capture.modeSelected.connect(self.picking.select_mode)
        self.menus.capture.delayChanged.connect(self.delayed.set_delay)
        # The row's delay is the same delay (#73). Connected here rather than
        # beside the chooser's other signals, because `delayed.delay` and
        # `menus.capture` have to exist before the first change can land.
        self.chooser.delayChanged.connect(self.delayed.set_delay)

        # Hovering a control names it in the strip, and only there -- see
        # `ToolHintStrip` and `FloatingBar.eventFilter`.
        self.bar.toolHovered.connect(self.tool_hint.preview_tool)
        self.bar.controlHovered.connect(self.tool_hint.preview_control)
        self.bar.toolUnhovered.connect(self.tool_hint.sync)

    def _build_notices_and_close_button(self, hints_enabled: bool) -> None:
        """`__init__`, last of the chrome: the toast, the destination menu's
        slot and guard, the hint HUD and the close button.
        """
        self.notices = Notices(self, hints_enabled)
        self.fade = ChromeFade(self)

    def _remember_destination(self, after: str) -> None:
        """Persist the destination the user just picked, so the next snip
        opens on it.

        The handoff's rule was that the per-snip control never writes back
        -- Settings held the destination, and the chooser and the split
        button's caret were both one-snip overrides. In practice that read
        as the control being broken: picking Copy, taking the snip, and
        finding the next one back on Open again looks like the choice was
        ignored, and it is the second-most-changed setting in the app after
        the mode itself. Reported as "how come this isnt saving my last
        selected option, like i picked copy?". Last-used-wins is the rule
        now, and the Settings radio is a starting point rather than a
        fixed default -- it will show whatever was last chosen here.

        The two sides keep their own answer. `after` on the record side is
        drawn from a different vocabulary (`tokens.RECORD_AFTER_ROWS`:
        Copy/Save/Open) and has its own stored key, so writing a recording
        destination into the stills one would leave the stills chooser
        seeded from a value its own menu cannot show.
        """
        if self.chooser.kind == "record":
            setup_desktop.save_recording_after(after)
        else:
            setup_desktop.save_after_capture(after)

    def set_selection(self, rect: QRect | None) -> None:
        """Set the current selection (window coordinates) and repaint."""
        chrome_before = self.selection_painter.chrome_region()
        self.selection.place(rect, self.desk.pictured)
        if rect is None:
            # Nothing left for a read still out to hide anything in.
            self.hiding.discard()
        self._sync_bar_visibility()
        self._sync_chooser_visibility()
        if rect is not None:
            self.recording.reframed(rect)
        # Follows the selection onto its monitor, like every other piece of
        # chrome -- see `notices.place_close_button`.
        self.notices.place_close_button()
        if chrome_before.isEmpty() or rect is None or self.picking.window_armed:
            # Into or out of having a selection at all: the scrim, the
            # hover previews and the eyedropper all change with that, so
            # everything is repainted. So is a window being hovered in
            # Window mode: its title chip sits outside the chrome region,
            # and a hover is a handful of repaints, not one per mouse move.
            self.update()
        else:
            # One selection to another -- every step of a drag. Repainting
            # the whole window here pushed every monitor's pixels to the
            # screen on each mouse move.
            self.update(chrome_before + self.selection_painter.chrome_region())

    # -- capture-mode popover (SNX-44) --------------------------------------

    # -- the bar's menus -----------------------------------------------------

    # -- dragging the bar (#50) ------------------------------------------------

    def _on_bar_dragged(self) -> None:
        """What still hangs off the bar -- the strip naming the tool --
        follows it, clamped into `placement.bar_bounds`: the usable area of whichever
        monitor the drag has taken the bar to.
        """
        self.tool_hint.sync()

    def _remember_bar_position(self, monitor: str, x: float, y: float) -> None:
        """Keep where the bar was dragged to for the next snip with no room:
        the monitor, relative to the selection's, and the fraction of its
        travel there that `FloatingBar.spot` describes -- not pixels, so it
        still means somewhere on a monitor of another size.
        """
        setup_desktop.save_bar_position(setup_desktop.BarPosition(monitor, (x, y)))

    # -- the watermark (#69) ---------------------------------------------------

    _CHOOSER_TOP_MARGIN = 28

    def _apply_idle_cursor(self) -> None:
        """The pointer when nothing is being dragged, resized or hovered.

        With nothing selected the frozen frame is the target whatever mode
        is showing, so the crosshair is the invitation. Picking a mode no
        longer arms it (#66): the row stays up and a drag works from the
        moment the overlay opens, so there is no armed state to wait for.
        The row keeps its own arrow (`ChooserRow`).
        """
        if self.selection.rect is None:
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.unsetCursor()

    # -- delayed re-capture (SNX-50) -----------------------------------------
    # docs/design/overlay-redesign.md's "Capture modes" entry for Delay is
    # the authority: "Off / 3s / 5s / 10s. When set, the overlay dismisses,
    # waits, re-grabs and re-opens. Show a countdown." The re-grab is a
    # second, independent call through `delayed.registry` -- the same
    # `BackendRegistry` the first frame came through, per CLAUDE.md's one
    # architectural rule applying to this grab exactly as it does to the
    # first -- never a re-use of `desk.frame` as it stood before the wait.

    def _show_again(self) -> None:
        """Back on screen after the delay, in front and with the keyboard.

        A plain `show()` put the window back and no more. The countdown is
        for setting something up in another window, so that window has the
        foreground by now, and on Windows it kept every key: Esc, Enter and
        the tool letters did nothing until the overlay was clicked. The same
        three steps `show_on_screen` ends on, for the same reason.
        """
        self.show()
        self.raise_()
        self.activateWindow()
        platform.current.take_keyboard_focus(self)

    def replace_frame(self, frame: Frame) -> None:
        """Replace the frozen pixels, keeping what the user has set -- tool,
        style, mode, destination -- and nothing that was about the old ones.

        Marks go. They were drawn on what is no longer there, and left in
        place they came out in the next picture, over pixels nobody put them
        on. So do Hide sensitive's boxes and what it knows it has read.
        """
        self.ink.reset()
        self.hiding.reset()
        self.reframing.handle = None
        self.region_drag.anchor = None
        if self.desk.replace_frame(frame):
            self.placement.chooser_monitor = None
            self.picking.hovered_monitor = None
            self.chooser.set_monitor_count(len(self.desk.monitors))
        # The pinned size first, or a desk that changed during the wait is
        # squeezed into the old one by the setGeometry after it.
        self.setFixedSize(
            round(frame.logical_size.width()), round(frame.logical_size.height())
        )
        self.setGeometry(
            round(frame.logical_origin.x()),
            round(frame.logical_origin.y()),
            round(frame.logical_size.width()),
            round(frame.logical_size.height()),
        )
        self.notices.hud.setGeometry(0, 0, self.width(), design.tokens.Metric.HUD_H)
        # Last region is measured against the frame, and this is a new one.
        self.last_region.seed()
        self.set_selection(None)

    # -- Window / Full screen capture modes (SNX-48) -------------------------
    # docs/design/overlay-redesign.md's "Capture modes" section is the
    # authority: "Window -- hover highlights the window under the cursor
    # (snap the selection to its frame); click accepts it. Then annotation
    # proceeds identically" and "Full screen -- selection = the whole
    # display." Both hand their result to this window's own `set_selection`
    # rather than confirming it into a separate editor -- the whole
    # point of this ticket is that the result stays open for re-framing
    # and in-place annotation exactly like a dragged selection.

    def _commit_selection(self, rect) -> None:
        """A selection stops being provisional here.

        Each capture mode arrives by its own route -- a region drag's
        release, a click on a window, Full screen's immediate snap -- and
        this is the one moment they all agree the
        user has actually chosen something. `instant` (`tokens.
        AFTER_CAPTURE`) finishes the snip from here, which is why it needs
        a funnel of its own rather than hanging off `set_selection`: that
        one also runs on every mouse-move of a live drag, and finishing on
        the first pixel of a drag is not what "instant" means.

        Identical to Copy on the floating bar, deliberately -- same
        `copy()`, same dismissal, same toast. Instant is not a second way
        to finish a snip, it is the same one with nothing in front of it.

        `load_instant_saves` (SNX-111) is the one thing that turns this
        into Save instead: `edit`/`review` already have a bar to press
        Copy or Save on, but `instant` skips the bar entirely, so without
        this check it could never do anything but copy -- the "Save
        silently" destination the old three-way menu had lost.
        """
        self.selection.opened_on_region = False
        self.set_selection(rect)
        if self.chooser.kind == "record":
            self.recording.arm(rect)
            return
        self.hiding.start()
        if self.outcome == "instant":
            # Both of these wait for a Hide sensitive read that is still
            # out -- see `hiding.holds` -- so an instant snip
            # stays up, saying it is checking, until its boxes are on.
            self.delivery.finish_instantly()

    def absolute_selection(self) -> QRectF | None:
        """The current selection in absolute virtual-desktop coordinates,
        or None if there isn't one.

        Read by `app.py` when a recording actually starts, rather than the
        rect handed over at commit time: the ready stage exists so the
        region can be reframed, and a recording that filmed the rectangle
        the user *first* dragged would make those handles a lie.
        """
        if self.selection.rect is None:
            return None
        return self.desk.to_absolute_rect(self.selection.rect)

    def to_local_point(self, absolute_point: QPointF) -> QPointF:
        """For the chrome `app.py` places inside this window."""
        return self.desk.to_local_point(absolute_point)

    @property
    def save_error(self) -> str | None:
        return self.delivery.save_error

    @property
    def counting_down(self) -> bool:
        """Hidden on purpose, waiting out the capture delay."""
        return self.delayed.counting_down

    def prepare_recording_handoff(self) -> None:
        self.recording.prepare_handoff()

    def _hide_session(self) -> None:
        if self._on_session_hide is not None:
            self._on_session_hide(self)

    def _restore_session(self, frame: Frame | None) -> Frame | None:
        if self._on_session_restore is None:
            return None
        return self._on_session_restore(self, frame)

    def glass_backdrop(self) -> "tuple[QImage, QRectF]":
        """What the chrome over this window is glass over (`snipux.glass`):
        the frozen frame's image, and the rect of this window it is painted
        across -- window-local logical, and all of it, as `paintEvent`'s
        layer 1 draws it.

        The frame as captured rather than `ink_painter.base_layer`, and without
        the scrim: a crop of it holds for the whole snip, where one taken
        from either of those would be retaken with every blur mark
        committed or every re-frame of the selection that passed under a
        bar. docs/design/bars/divergences.md 22.
        """
        return self.desk.frame.image, QRectF(self.rect())

    @property
    def outcome(self) -> str:
        """What should happen to this snip once it is taken.

        Always a value, never None: the chooser is seeded from Settings at
        launch, so "the user did not say" and "the user chose what Settings
        already said" are the same answer -- and the per-snip control is
        allowed to differ without writing back, per the handoff.
        """
        return self.chooser.after

    def _sync_chooser_visibility(self) -> None:
        """Put the chooser in the state the selection calls for (#66).

        Nothing selected: the row, on the monitor being worked on
        (`placement.active_monitor`), because there is still a question to
        answer. A Window-mode hover is not a selection -- nothing is chosen
        until the click -- so the row stays up through it, as it does
        through Full screen's monitor preview.

        Selected: the row collapses to its tab the moment a selection
        appears, on the selection's own monitor (`placement.monitor`), since
        every piece of chrome goes where the capture is (#49). The tab or
        Space reopens the row over the selection without disturbing it.

        Hidden outright while a recording is armed: `app.py` holds that
        state, and a mode picked from a reopened row would pull the region
        out from under it.
        """
        selected = self.selection.rect is not None and not self.picking.window_armed
        if selected and not self._chooser_had_selection:
            self.chooser.collapse()
        elif not selected and self.chooser.phase != "choosing":
            self.chooser.reopen()
        self._chooser_had_selection = selected
        if (
            not self.isVisible()
            or not self._session_active
            or self.recording.armed
        ):
            self.chooser.hide_all()
            return
        monitor = self.placement.monitor() if selected else self.placement.active_monitor()
        # The chooser hangs from the top edge, so it is the surface the
        # desktop's own bar hides -- give it the part of the monitor it can
        # actually use.
        # Converted by the frame's origin, like every other absolute rect
        # this window places, rather than by `geometry().topLeft()`. The two
        # agree only while the window is exactly where it was put, and on
        # Wayland a client is never told where its window is -- so a primary
        # monitor anywhere but the desktop's origin put the row off it.
        self.chooser.set_screen(
            self.desk.usable_area(monitor),
            QPoint(
                round(self.desk.frame.logical_origin.x()),
                round(self.desk.frame.logical_origin.y()),
            ),
        )

    def _on_chooser_after_changed(self, _after: str) -> None:
        self.destinations.sync_face()

    def _on_chooser_kind_changed(self, kind: str) -> None:
        """The stills/record switch flipped.

        Over a selection that is already made, Record is the user choosing
        to film it, so it is committed the way a drag on the record side
        is: armed, with the stills bar away. Nothing listened for the flip
        before, so the toolbar stayed up, nothing was armed and Enter took
        a screenshot of the region a recording had just been asked for.

        Only a selection the user made. A rectangle this window recalled
        by itself is an offer, and arming a recording of it because the
        side was flipped is not something anyone asked for
        (`last_region.preselect`). Nor on a surface the session is not on:
        `adopt_preselection_state` seeds the kind on one, and seeding must
        not arm anything.
        """
        if (
            kind == "record"
            and self._session_active
            and self.selection.rect is not None
            and not self.selection.recalled
            and not self.picking.window_armed
            and not self.region_drag.is_active
        ):
            self._commit_selection(self.selection.rect)
            return
        # The stills bar is gated on the kind, and the size chip words
        # itself by it.
        self._sync_bar_visibility()
        self.update()

    def _on_chooser_mode(self, mode: str) -> None:
        """A mode armed from the chooser. One piece of state, two surfaces:
        the bar's own chip is seeded from the same value.
        """
        if not self._accept_session_interaction(replace_selection=True):
            return
        self.picking.select_mode(mode)

    def _on_chooser_immediate(self, mode: str) -> None:
        """A mode with nothing left to aim at fires the grab rather than
        arming: Browser, and Full screen on a desk with one monitor
        (`Chooser._fires_immediately`).
        """
        if not self._accept_session_interaction(replace_selection=True):
            return
        self.picking.select_mode(mode)

    def _accept_session_interaction(self, *, replace_selection: bool = False) -> bool:
        """Ask a multi-output owner whether this surface may act."""
        return self._interaction_gate is None or self._interaction_gate(
            self, replace_selection
        )

    def set_session_active(self, active: bool) -> None:
        """Show chrome only on the surface handling this shared session."""
        self._session_active = bool(active)
        if not active:
            self.selection_painter.ants_timer.stop()
            self.menus.hide_all()
            self.notices.hide()
            self.chooser.hide_all()
            return
        if not self.isVisible():
            return
        self.selection_painter.ants_timer.start()
        self._sync_bar_visibility()
        self.notices.show()
        self._sync_chooser_visibility()

    def adopt_preselection_state(self, other: "OverlayWindow") -> None:
        """Continue ``other``'s uncommitted chooser state on this output.

        Wayland cannot move one fullscreen surface across outputs. Each
        output therefore keeps its own surface, and the surface under the
        pointer adopts the shared mode before it handles that pointer. No
        pixels are recaptured and no window is remapped.
        """
        if self is other:
            return
        # A rectangle this window recalled as it opened is the one thing
        # here that is not `other`'s to replace: it is on this screen
        # because the last snip was, and it used to vanish the moment the
        # pointer arrived to use it. It gives way only to something the
        # user has since armed on the other screen.
        keeps_recalled = (
            self.selection.recalled
            and self.selection.rect is not None
            and other.chooser.kind == "stills"
            and not other.picking.window_armed
            and not other.picking.monitor_armed
        )
        self.picking.mode = other.picking.mode
        self.delayed.delay = other.delayed.delay
        self.delayed.waited = other.delayed.waited
        self.chooser.set_kind(other.chooser.kind)
        self.chooser.set_after(other.chooser.after)
        self.chooser.set_delay(other.chooser.delay)
        if not keeps_recalled:
            self.chooser.set_mode(other.chooser.mode, announce=False)
        self.chooser.set_hide_sensitive(other.chooser.hide_sensitive)
        self.chooser.set_record_cursor(other.chooser.record_cursor)
        self.bar.set_capture_mode(other.picking.mode)
        self.menus.capture.set_delay(other.delayed.delay)
        self.picking.window_armed = other.picking.window_armed
        self.picking.monitor_armed = other.picking.monitor_armed
        self.picking.hovered_window = None
        self.picking.hovered_monitor = None
        if not keeps_recalled:
            self.set_selection(None)
            self.chooser.reopen()
        self._sync_chooser_visibility()
        self._apply_idle_cursor()

    def _sync_bar_visibility(self) -> None:
        """Show/hide and reposition the floating bar to match `selection.rect`.

        Guarded on `self.isVisible()` -- not just "is there a selection" --
        so this window's own many pixel-sampling tests, none of which ever
        call `.show()`, never end up with the bar painted into a `grab()`
        they didn't ask for: a child widget's own `.show()` call is enough
        to make Qt paint it in a `grab()` regardless of whether this window
        itself was ever shown, so visibility has to be gated here rather
        than unconditionally following `selection.rect`.
        """
        # The annotation bar belongs to stills. Gated on the *kind* rather
        # than on `recording.armed`, because the bar follows the
        # selection and a selection exists from the first pixel of a drag
        # -- so gating on "armed" showed the whole screenshot toolbar for
        # the length of every recording drag and only hid it on release.
        # Reported twice as "i shouldnt see the whole screenshooting tools".
        # `instant` is the same case one step further on: the snip finishes
        # on the release that ends the drag (`_commit_selection`), so a
        # toolbar shown while dragging exists only to disappear -- offering
        # a pen for a snip that is already on its way to the clipboard. What
        # the user asked to see is the region they are cutting, which is
        # what is left once the bar goes.
        # A hovered window in Window mode is a preview, not a selection:
        # the bar came up under each one, jumped to the next, and armed the
        # pen while the mode was still asking which window.
        if (
            not self._session_active
            or self.recording.armed
            or self.picking.window_armed
            or self.chooser.kind == "record"
            # Except over the rectangle Last region opened on: no release is
            # coming to finish it, and without the bar there was nothing to
            # press and no tool to use, only a region to drag out again.
            or (self.outcome == "instant" and not self.selection.opened_on_region)
        ):
            self.menus.hide_all()
        elif self.selection.rect is not None and self.isVisible():
            self.destinations.sync_face()
            self.tools.arm_default()
            self.bar.reposition(self.selection.rect, self.placement.bounds(), self.placement.bar_elsewhere())
            self.bar.show()
            self.tool_hint.sync()
        else:
            self.menus.hide_all()

    def _sync_bar_undo_redo(self) -> None:
        self.bar.set_undo_enabled(self.ink.can_undo)
        self.bar.set_redo_enabled(self.ink.can_redo)

    # -- toast (SNX-45) ------------------------------------------------------

    # -- top hint HUD (SNX-46) -----------------------------------------------

    # -- undo / redo / clear (SNX-39; SNX-70 folds the eraser in, SNX-72 the
    # -- clear button) ------------------------------------------------------
    # Two stacks of `_MarkAction`s, per docs/design/overlay-redesign.md's
    # "Undo / redo": undo pops the newest action off `_undo` and inverts it
    # onto `_redo`; redo pops it back and replays it onto `_undo`. Unlike
    # the plain end-of-list push/pop this used to be before SNX-70, each
    # action carries its own `index` -- needed now that an 'erase' can
    # remove from the middle of `ink.marks`, not just the end the way an 'add'
    # always does -- so undo/redo restore exactly the draw-order position
    # the action happened at either way. `index` is unused for a 'clear'
    # (SNX-72), which always empties/restores the whole list rather than
    # one position in it.

    def _cancel(self) -> None:
        """The close button's own handler (SNX-80): discard any ink and
        close, unconditionally, in the single click a visible button gets.

        Unlike `_handle_escape`'s two-stage discard-then-close -- which
        exists so a first press can back a mid-annotation user out of their
        ink without losing the overlay itself -- a click on a control whose
        whole point is "leave now" doesn't get to ask for a second one.
        `ink.empty` alone, not `discard()`: `discard()`'s own "Ink
        discarded" toast would never actually be seen, since this window is
        about to close and `hideEvent` hides `notices.toast` along with everything
        else, so showing it here would just be dead code with extra steps.
        """
        self.ink.empty()
        self.close()

    # -- copy / save (SNX-39) ----------------------------------------------
    # Both render fresh from `rendered_image()` at the moment they're
    # called, which is the actual fix this ticket makes: the old editor.py
    # flow (Editor.__init__) copied the raw, un-annotated capture to the
    # clipboard exactly once, before any annotation could exist, so the
    # clipboard never reflected marks made afterwards. The clipboard and
    # file writes themselves are `snipux.output`'s, looked up on the module
    # at call time so a test can patch them there.

    # SNX-62: the bar's Copy/Save buttons, unlike `copy()`/`save()`
    # themselves, must also end the snip -- taking a snip should end the
    # snip, the same as Enter's own copy-and-dismiss below already does.
    # Wired to these wrapper methods rather than closing inside `copy()`/
    # `save()` directly: those two stay pure flatten-and-emit actions,
    # callable (and tested) without a close side effect, e.g. from Enter's
    # own handler, which already pairs its own `self.close()` explicitly,
    # or from a test asserting on `notices.toast` after the call -- `hideEvent`
    # hides `notices.toast` along with everything else, so a `close()` buried
    # inside `copy()`/`save()` would make that toast invisible again before
    # a caller ever got to look at it.

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._session_active:
            self.set_session_active(False)
            return
        # The ants only cost frames while actually on screen -- the
        # acceptance criterion is explicit that the timer must not keep
        # ticking (and scheduling repaints) once the overlay is hidden.
        self.selection_painter.ants_timer.start()
        # A selection set before this window was ever shown (e.g. a mode
        # that seeds one at construction time) needs the bar to catch up
        # now that `self.isVisible()` has actually become true.
        self._sync_bar_visibility()
        # Placed again: with nothing selected it follows the pointer, which
        # may have moved between building this window and showing it.
        self.notices.show()
        self._sync_chooser_visibility()
        self.hiding.on_shown()
        # A crosshair from the first frame: a drag works before any mode is
        # picked, and the move handler only takes over once the pointer moves.
        self._apply_idle_cursor()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.selection_painter.ants_timer.stop()
        # A window-sized image; not worth holding while nothing shows it.
        self.ink.layers.release_ink_layer()
        self.menus.hide_all()
        self.notices.hide()
        self.chooser.hide()

    def closeEvent(self, event) -> None:
        # Transparent before the unmap, never after. Mutter stages an unmap
        # the way it stages a map -- scaling the window down and away --
        # which over a frozen desktop is the expanding page in reverse, and
        # just as wrong: finishing or cancelling a snip should hand the
        # desktop back, not play something on the way out. Setting opacity
        # here means the compositor has the property before it is asked to
        # withdraw the window, so it shrinks something already invisible.
        #
        # Done synchronously rather than by deferring the close a frame:
        # `close()` is what tells `AppController` the session is over, and a
        # close that only takes effect a few milliseconds later would let a
        # second shortcut press inside that gap be refused as "an overlay is
        # already open".
        if not self._map_animation_skipped:
            self.setWindowOpacity(0.0)

        # Deliberately not hideEvent: `delayed.start` (SNX-50)
        # also plain-hides this same window mid-countdown and re-shows it
        # in place a moment later. Only an actual close() means the session
        # itself is over.
        self.tools.remember_last()
        self.hiding.close()
        super().closeEvent(event)
        if self._on_dismissed is not None:
            self._on_dismissed()

    # How long to stay invisible while the compositor plays its map
    # animation. GNOME's is in this range; erring slightly long costs a few
    # imperceptible milliseconds, erring short lets the tail of the scale-up
    # show, which is the whole point of the exercise.
    _REVEAL_DELAY_MS = 220

    def _reveal(self) -> None:
        """Full opacity, once the compositor has finished staging the map.

        Guarded on still being visible: Esc, or a second request forwarded
        in, can close this window inside the delay, and reviving a closed
        overlay by setting its opacity would be worse than the animation
        ever was.
        """
        if self.isVisible():
            self.setWindowOpacity(1.0)

    def show_on_screen(self, screen: QScreen | None) -> None:
        """Show this window, positioned for whichever session type the
        caller (`open_overlay`) already detected -- never assumed here.

        `screen` is None for X11 (and for any caller with no real `QScreen`
        to hand, e.g. the offscreen platform tests run under): plain
        `show()`, which lands this window at the geometry `__init__`
        already set via `setGeometry(frame.logical_origin, ...)` -- X11
        honours a client's requested position, so that alone is correct
        and unchanged from before this ticket.

        `screen` given means Wayland: a client there cannot choose its own
        window's position at all (SNX-58) -- the compositor decides, and
        a plain shown window routinely lands away from the real pixels the
        frame was captured from, which is what read as the desktop
        appearing twice, shifted. Fullscreen is the one state whose
        placement *is* the compositor's job, guaranteed to match `screen`
        exactly, so this requests that instead of a plain shown geometry.
        `winId()` forces the native window to exist first -- `windowHandle()`
        is None until it does -- so `setScreen` has something to act on.
        """
        if screen is None:
            if self._map_animation_skipped:
                # A window type the compositor maps without animating
                # (`Platform.skip_map_animation`): nothing to wait out, so
                # nothing to hide. And nothing rendered beforehand: `grab()`
                # paints into a pixmap of its own, not this window's
                # backing store, so the exposure paints the whole frame
                # again regardless. Measured on Windows, the frozen screen
                # appears about 8 ms sooner without it.
                self.show()
            else:
                # Rendered once before mapping, so everything the first
                # paint needs is already built by the time the window is
                # revealed.
                self.grab()
                # Mapped transparent, then revealed. Mutter stages a newly
                # mapped window by scaling it up into place, and over a frozen
                # desktop that reads as a page expanding across the very area
                # being captured -- a recording of it shows a shrunken copy of
                # the desktop sliding outwards. Where the platform cannot map
                # this window without it, and X11BypassWindowManagerHint would
                # cost the window the keyboard focus it lives on (recorded
                # where the flags are set), the compositor plays the animation
                # on something invisible.
                self.setWindowOpacity(0.0)
                self.show()
                QTimer.singleShot(self._REVEAL_DELAY_MS, self._reveal)
        else:
            placed_without_fullscreen = platform.current.place_capture_overlay(
                self, screen
            )
            self.winId()
            handle = self.windowHandle()
            if handle is not None:
                handle.setScreen(screen)
            if placed_without_fullscreen:
                self.show()
            elif self._map_animation_skipped:
                self.showFullScreen()
            else:
                self.setWindowOpacity(0.0)
                self.showFullScreen()
                QTimer.singleShot(self._REVEAL_DELAY_MS, self._reveal)
        # Above every other window and focused the moment it opens, per
        # the acceptance criterion -- WindowStaysOnTopHint alone (set in
        # __init__) keeps it on top but doesn't itself force keyboard
        # focus, particularly right after a fullscreen state change.
        self.raise_()
        self.activateWindow()
        # And `activateWindow()` is only a request. On Windows it is one the
        # system refuses for a process that is not already in front, which
        # this one never is: the hotkey fires while something else has the
        # foreground. The overlay then sat on top of everything, visible and
        # fullscreen, while every keystroke went to the window behind it --
        # not one shortcut in the application worked. The seam is what
        # actually takes the keyboard where a platform needs more than the
        # request; on Linux it is already done and this reports so.
        platform.current.take_keyboard_focus(self)

    # -- keyboard shortcuts (SNX-47) -----------------------------------------
    # docs/design/overlay-redesign.md's "Keyboard" table is the authority: a
    # tool letter from tokens.SHORTCUTS, Ctrl+Z / Ctrl+Shift+Z for undo/redo,
    # Enter to copy-and-dismiss, and Esc, whose second stage the table
    # explicitly leaves for us to decide -- see _handle_escape. The tool
    # letters, Enter and `?` are suppressed outright while a text label or a
    # slider has focus, per the table's own closing line -- see
    # _shortcuts_suppressed. SNX-65 adds one more the table predates: `?`
    # toggles `notices.hints_enabled`, the reachable-without-a-file escape hatch for
    # the shortcut list now that the HUD it lives in is off by default.
    #
    # SNX-79: Escape and undo/redo are carved out of that suppression.
    # Touching the stroke slider is part of ordinary use, and a focused
    # slider or label must never leave the user with no way to close this
    # modal, full-screen window, nor with a broken undo stack -- see
    # keyPressEvent, which checks for those before _shortcuts_suppressed()
    # rather than after.

    def _shortcuts_suppressed(self) -> bool:
        """True while keyboard focus is on a widget these shortcuts must
        leave alone: a slider or a text-editing widget -- `QLineEdit` is
        what the text tool's own label editor (`ink.text_editor.field`) is, per
        `shapes.Text`'s docstring, mirroring editor.py's
        `Canvas._ensure_text_edit`. The style popover's own sliders never
        take focus, for exactly this reason: its keys have to keep working
        while it is open.

        `self.focusWidget()`, not the process-wide `QApplication.
        focusWidget()`, is enough here: every widget these shortcuts must
        yield to lives inside this window, and `QWidget.focusWidget()`
        reports a child that's been given focus via `setFocus()` regardless
        of whether this window itself is ever shown -- which is what lets a
        test give a slider focus without a real, visible window.
        """
        return isinstance(self._focused_child(), (QSlider, QLineEdit))

    def _focused_child(self) -> QWidget | None:
        """The child holding keyboard focus, or None -- counting a hidden one
        as none. With no button able to take focus (see `_CloseButton`),
        a label the text tool hides has nowhere to hand focus on to, and Qt
        leaves it named as the focus widget; read as focused, it would
        swallow Escape and suppress every shortcut after the first label.
        """
        # `isHidden()`, not `not isVisible()`: a child of a window that was
        # never shown is not visible either, and the suppression tests give
        # a slider focus in exactly such a window.
        focus = self.focusWidget()
        return focus if focus is not None and not focus.isHidden() else None

    def _handle_escape(self) -> None:
        """Two-stage Esc -- the decision the spec leaves to us: "in the real
        app decide whether Esc should also dismiss the overlay, and if so
        make it two-stage (ink first, then close)." While any ink is
        present, the first press only discards it (`discard()`, which
        toasts "Ink discarded") and leaves the overlay open so re-framing
        can continue; once there is nothing left to discard, the next press
        closes the overlay without capturing.
        """
        if (
            self.selection.rect is not None
            and not self.picking.window_armed
            and not self.recording.armed
            and self.chooser.phase == "choosing"
        ):
            # The row reopened over a selection: stepping back is folding it
            # away again, before anything is discarded.
            self.chooser.collapse()
        elif self.ink.drawn_in_selection():
            # Only ink that is showing, and that somebody drew. Marks a redrawn selection left
            # behind are kept on purpose (`mousePressEvent`), and stopping
            # here to "discard" what nobody can see cost a press that
            # appeared to do nothing.
            self.ink.discard()
        elif self.selection.rect is not None and not self.recording.armed:
            # Back a stage, not out. The handoff's post-selection bars carry
            # no mode control -- its legend reads "Esc back" -- so once the
            # chip left this bar, Esc became the only way to reach the mode
            # again. Cancelling the whole snip instead would mean a
            # mis-picked mode cost the selection too.
            #
            # A recording that is already armed is excluded: `app.py` holds
            # state for it, and its own Esc path cancels that properly
            # rather than leaving a bar attached to a region this window
            # just dropped.
            self.set_selection(None)
            self.chooser.reopen()
            self._sync_chooser_visibility()
            self._apply_idle_cursor()
        else:
            self.close()

    def _abandon_text_entry(self, label: QLineEdit) -> None:
        """Escape's first stage while a label is focused (SNX-79): empties
        and hides the field instead of committing it as a Text mark, so
        typing a word into a label and then hitting Escape abandons that
        label rather than saving it.

        Clearing the text before hiding matters for the real text-tool
        editor (`ink.text_editor.field`): hiding a focused `QLineEdit` fires
        `editingFinished` synchronously (see `_commit_text`'s own
        docstring), and `_commit_text` only calls `add_mark`
        `if self.ink.text_editor.field.text():` -- with the field already emptied that
        guard is false, so the existing commit path discards the label
        itself instead of this needing a second, parallel way to do it.
        Hiding also returns keyboard focus to this window (Qt's normal
        behaviour when a focused child is hidden -- see `_shortcuts_
        suppressed`'s use of `focusWidget()`), which is what lets the
        *next* Escape reach `_handle_escape` directly instead of bubbling
        back through here.

        Takes the focused label as a parameter rather than reading
        `self.ink.text_editor.field` because `TestKeyboardShortcutSuppression` (SNX-47)
        stands in a bare `QLineEdit` for the real editor to test suppression
        generically -- this must abandon whichever label actually has focus.
        """
        self.ink.text_editor.abandon()

    def keyPressEvent(self, event) -> None:
        # With a window per monitor, the one holding the keyboard is not
        # always the one being worked on: hovering another monitor moves the
        # session there and leaves the keyboard behind. A key is for the
        # window the session is on. Handled here instead, P for the pen on
        # one monitor threw away the selection on the other.
        target = self._session_key_target() if self._session_key_target else self
        if target is not self:
            target.keyPressEvent(event)
            return
        if not self._accept_session_interaction(replace_selection=True):
            return
        key = event.key()
        modifiers = event.modifiers()

        # Esc while Hide sensitive is still reading cancels the snip
        # outright. Stepping back a stage, as Esc does otherwise, would
        # leave a way to carry on with a selection nothing had checked.
        # Not over ink or a label being typed, though: a selection reframed
        # after it was marked up is read again, and Esc in that moment is
        # about the ink, not a reason to lose the whole snip.
        if (
            key == Qt.Key.Key_Escape
            and self.hiding.awaiting()
            and not self.ink.drawn_in_selection()
            and not self.ink.text_editor.is_active()
        ):
            self.close()
            return

        # Ahead of the chooser, which reads a bare Escape as cancelling the
        # snip: with Full screen armed it leaves the mode instead -- see
        # `picking.leave_monitor_mode`.
        if key == Qt.Key.Key_Escape and self.picking.monitor_armed:
            self.picking.leave_monitor_mode()
            return
        if key == Qt.Key.Key_Escape and self.region_drag.is_active:
            self.region_drag.cancel()
            return

        # The chooser's shortcuts are live whenever its row is: while
        # nothing is selected, and again if Space reopens the row over a
        # selection. The letters belong to whichever is actually on screen
        # -- with the row up they pick a capture mode, and with it collapsed
        # they are the bar's tools.
        #
        # Reopening used to leave them dead: the row sat there printing R,
        # W, F and A down its menu while none of them did anything, because
        # this asked only whether a selection existed. Reported as "if i
        # make a selection i cant hot key to switch to another method" --
        # and the row is the one thing on screen claiming you can.
        if (
            self.selection.rect is None
            and not self._shortcuts_suppressed()
            and self.chooser.handle_key(key, event.text(), modifiers)
        ):
            return

        # Escape is deliberately not forwarded here: with a selection it
        # folds the row and keeps the snip (below), where the chooser reads
        # a bare Escape as cancelling outright. Everything else the row
        # advertises is its own again for as long as it is on screen.
        if (
            self.selection.rect is not None
            and self.chooser.phase == "choosing"
            and key != Qt.Key.Key_Escape
            and not self._shortcuts_suppressed()
            and self.chooser.handle_key(key, event.text(), modifiers)
        ):
            return

        # With a selection the letters are the bar's tools, but Space is
        # still the chooser's: it opens the row from its tab, and folds it
        # back over the selection it left alone.
        if (
            key == Qt.Key.Key_Space
            and self.selection.rect is not None
            and not self.picking.window_armed
            and not self.recording.armed
            and not self._shortcuts_suppressed()
        ):
            if self.chooser.phase == "collapsed":
                self.chooser.reopen()
            else:
                self.chooser.collapse()
            return

        # Escape is the way out of this modal, full-screen window and must
        # work regardless of which child holds focus (SNX-79) -- checked
        # ahead of _shortcuts_suppressed() so a focused slider or label never
        # swallows it. Reaching this method at all already means the focused
        # child declined the key itself: neither QSlider nor a plain
        # QLineEdit handles Escape, so Qt's normal unhandled-key propagation
        # bubbles it up here exactly as if nothing had focus.
        if key == Qt.Key.Key_Escape:
            focus = self._focused_child()
            if isinstance(focus, QLineEdit):
                self._abandon_text_entry(focus)
            # A menu that is open is what Esc closes first, and closing it
            # costs nothing else.
            elif not self.menus.close():
                self._handle_escape()
            return

        # Same SNX-79 carve-out for undo/redo. A label's own Ctrl+Z /
        # Ctrl+Shift+Z never reaches this method in the first place --
        # QLineEdit handles those itself, for its own text-undo, before they
        # can bubble -- so this only ever runs here with a slider (or
        # nothing) focused, and no isinstance check is needed the way Escape
        # above needed one.
        #
        # Exact-equality modifier check, not bitwise: Ctrl+Shift+Z's
        # modifier set includes ControlModifier, so a bitwise "is Control
        # held" test would swallow every redo as an undo. Same trap
        # editor.py's own `_undo_redo_action` docstring documents.
        if key == Qt.Key.Key_Z and modifiers == (
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
        ):
            self.ink.redo()
            return
        if key == Qt.Key.Key_Z and modifiers == Qt.KeyboardModifier.ControlModifier:
            self.ink.undo()
            return

        if self._shortcuts_suppressed():
            super().keyPressEvent(event)
            return

        # Arrow keys nudge the selection (#88); Alt+arrow resizes it
        # instead. Guarded on a real, confirmed selection -- not the live
        # preview `picking.window_armed`/`picking.monitor_armed` set while a pick is
        # still in progress, which nothing here should be walking around.
        if (
            key in NUDGE_KEY_DELTAS
            and self.selection.rect is not None
            and not self.picking.window_armed
            and not self.picking.monitor_armed
        ):
            self.reframing.nudge(key, modifiers)
            return

        if key in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
            # Enter fires the stage's primary action, and on a recording
            # that is Record -- not Copy. Without this branch it took a
            # *screenshot* of the region a recording was being set up
            # around and put that on the clipboard, which is the wrong
            # capture, the wrong destination and the wrong kind entirely.
            if self.recording.armed:
                self.recording.start()
                return
            if self.selection.rect is None or self.region_drag.is_active:
                # Nothing to copy (and dismiss) without a selection yet. One
                # still being dragged out commits on its own release; taken
                # here it was whatever the last move drew, down to nothing
                # at all -- and an empty crop came out as the whole screen.
                return
            if self.chooser.kind == "record":
                # On the record side and not armed: the recording was
                # refused, or the region is one this window recalled. Enter
                # asks for the recording; it never means a screenshot here.
                if not self.picking.take_hovered_window():
                    self._commit_selection(self.selection.rect)
                return
            self.delivery.copy_from_key()
            return

        # Ctrl+C means copy everywhere else on the desktop, and Snipping Tool
        # users press it by habit. Without this it fell through to C, the
        # Callout letter: the snip armed a tool and the clipboard kept
        # whatever it held before.
        #
        # Nothing on the record side, armed or not: a still of the region a
        # recording is being set up around is the wrong capture, exactly as
        # it was for Enter above. The handoff gives Ctrl+C no meaning there,
        # so it has none.
        if key == Qt.Key.Key_C and modifiers == Qt.KeyboardModifier.ControlModifier:
            if (
                self.selection.rect is not None
                and not self.region_drag.is_active
                and not self.recording.armed
                and self.chooser.kind != "record"
            ):
                self.delivery.copy_from_key()
            return

        # The tool and style letters are bare keys. A chord that happens to
        # end in one (Ctrl+X, Alt+R) is somebody else's shortcut, not a
        # request to switch tools.
        if modifiers & (
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.AltModifier
            | Qt.KeyboardModifier.MetaModifier
        ):
            # Except AltGr, which Windows reports as Ctrl+Alt: on German and
            # French layouts it is how [ and ] are typed at all.
            alt_gr = (
                modifiers & Qt.KeyboardModifier.ControlModifier
                and modifiers & Qt.KeyboardModifier.AltModifier
                and event.text().isprintable()
                and event.text() != ""
            )
            if alt_gr and key in _STEP_KEY_CODES and self.tools.style_popover.handle_key(key):
                return
            super().keyPressEvent(event)
            return

        if self.bar.handle_tool_key(key):
            return

        # 1-7, [ ] and D style the active tool, whether the popover is open
        # or not, and never close it.
        if self.tools.style_popover.handle_key(key):
            return

        if key == Qt.Key.Key_Question:
            # SNX-65: hints default off now (see the "Top hint HUD" comment
            # block above `HintHUD`), so this is the escape hatch that keeps
            # the full shortcut list reachable without editing a file --
            # every button's own tooltip already names its own key, but `?`
            # is the one place the whole list reads together.
            self.notices.set_hints_enabled(not self.notices.hints_enabled)
            return

        super().keyPressEvent(event)

    # -- text tool (SNX-52) -------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.pointer.press(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.pointer.move(event):
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self.pointer.release(event)

    def event(self, event) -> bool:
        # Focus leaving the window takes any release with it.
        if event.type() == QEvent.Type.WindowDeactivate:
            self.pointer.end_drags()
        return super().event(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        # Every obscuring mark is already baked into this image. The scrim
        # leaves the selection out rather than painting it a second time, so
        # the hole shows exactly these pixels, undimmed and at 1:1.
        painter.drawImage(QRectF(self.rect()), self.ink_painter.base_layer())
        if self.recording.handoff_progress is not None:
            painter.setOpacity(1.0 - self.recording.handoff_progress)
        self.selection_painter.paint_scrim(painter)
        if self.selection.rect is not None:
            self._paint_selection(painter)
        self.pick_painter.paint(painter)
        painter.end()

    def _paint_selection(self, painter: QPainter) -> None:
        """Ink, watermark, frame, chips: in that order, and none of it but
        the first two has any part in an export."""
        self.ink_painter.paint(painter)
        self.watermark.paint(painter)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.selection_painter.paint_frame(painter)
        self.chips.paint(painter)
        self.eyedropper.paint(painter)

    # The three images below are built and cached by `inklayers.InkLayers`,
    # which also holds the reasoning for each; these hand it this window's
    # frame, marks and size.

    # -- selection frame: stroke -----------------------------------------

    # -- selection frame: corner brackets / handles ------------------------

    # The geometry itself is `selectionframe`'s; these put this window's
    # selection into it, and are what the paint and press handlers call.

    # -- chips above the selection (SNX-43) ---------------------------------

    # -- chrome that gives way to a tool working under it --------------------
