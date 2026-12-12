"""The overlay's window: what it is made of, and Qt's events routed to it."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QImage, QKeyEvent, QMouseEvent, QPainter, QPainterPath, QScreen
from PySide6.QtWidgets import QWidget

from snipux import design, platform
from snipux.annotaterail import AnnotateRail
from snipux.capture import BackendRegistry, Frame
from snipux.chooser import Chooser
from snipux.overlay.armedrecording import ArmedRecording
from snipux.overlay.barhost import BarHost
from snipux.overlay.barmenus import BarMenus
from snipux.overlay.chips import Chips
from snipux.overlay.modebadge import ModeBadge
from snipux.overlay.choosing import Choosing
from snipux.overlay.chromefade import ChromeFade
from snipux.overlay.delayedcapture import DelayedCapture
from snipux.overlay.delivery import Delivery
from snipux.overlay.desk import Desk
from snipux.overlay.destinations import Destinations
from snipux.overlay.edgemove import EdgeMove
from snipux.overlay.eyedropper import Eyedropper
from snipux.overlay.hiding import Hiding
from snipux.overlay.ink import Ink
from snipux.overlay.inkpainting import InkPainter
from snipux.overlay.keyboard import Keyboard
from snipux.overlay.lastregion import LastRegion
from snipux.overlay.markpick import MarkPick
from snipux.overlay.notices import Notices
from snipux.overlay.picking import Picking
from snipux.overlay.pickpainting import PickPainter
from snipux.overlay.placement import Placement
from snipux.overlay.pointer import Pointer
from snipux.capture.geometry import GeometryProvider
from snipux.overlay.reframing import Reframing
from snipux.overlay.regiondrag import RegionDrag
from snipux.overlay.scrolling import Scrolling
from snipux.overlay.selection import Selection
from snipux.overlay.selectionpainting import SelectionPainter
from snipux.overlay.session import Session
from snipux.overlay.showing import Showing
from snipux.overlay.switching import Switching
from snipux.overlay.tooloptions import ToolOptions
from snipux.overlay.tools import Tools
from snipux.overlay.watermarking import Watermarking
from snipux.overlay.webcamphoto import WebcamPhoto
from snipux.rail import MenuHost
from snipux.scrolling import ScrollRequest


class OverlayWindow(QWidget):
    """One frameless window over `frame`, where a snip is selected, re-framed
    and annotated in place. Per docs/design/overlay-redesign.md.

    It holds the parts and keeps them in step when the selection or the
    frame changes; what each of them knows is its own. Three constraints run
    through all of them:

    - The selection and every mark are in window coordinates, so re-framing
      moves the clip over marks that never move themselves. `desk` converts
      to the absolute logical coordinates of a frame and a provider.
    - The scrim is painted, never stacked. A translucent full-window child
      would sit above the ink and eat its mouse events.
    - Chrome never reaches the export. `delivery.rendered_image` flattens
      the marks and the watermark onto the frozen frame, and looks at no
      widget at all.
    """

    def __init__(
        self,
        frame: Frame,
        parent=None,
        hints_enabled: bool = False,
        geometry_provider: GeometryProvider | None = None,
        monitor_geometries: list[QRectF] | None = None,
        registry: BackendRegistry | None = None,
        on_dismissed: Callable[[], None] | None = None,
        on_captured: Callable[[QImage, Path | None], None] | None = None,
        on_pin_requested: Callable[[QImage, QRect], None] | None = None,
        on_recording_requested: Callable[[QRectF | None, str, str], bool | None] | None = None,
        on_recording_start: Callable[[], None] | None = None,
        on_scrolling_requested: Callable[[ScrollRequest], str | None] | None = None,
        on_webcam_requested: Callable[[], None] | None = None,
        on_recording_reframed: Callable[[QRectF], None] | None = None,
        on_recording_reselect: Callable[[], None] | None = None,
        interaction_gate: Callable[[OverlayWindow, bool], bool] | None = None,
        session_key_target: Callable[[], OverlayWindow] | None = None,
        on_session_hide: Callable[[OverlayWindow], None] | None = None,
        on_session_restore: Callable[[OverlayWindow, Frame | None], Frame | None] | None = None,
        kind: str = design.tokens.KIND_DEFAULT,
        asked_for: str = "",
    ):
        super().__init__(parent)
        self.desk = Desk(frame, monitor_geometries)
        self.selection = Selection()
        self.session = Session(
            self,
            gate=interaction_gate,
            key_target=session_key_target,
            on_hide=on_session_hide,
            on_restore=on_session_restore,
            on_dismissed=on_dismissed,
        )
        self.picking = Picking(self, geometry_provider)
        self.delayed = DelayedCapture(self, registry)
        self.recording = ArmedRecording(
            self, on_recording_requested, on_recording_start, on_recording_reframed,
            on_recording_reselect,
        )
        self.switching = Switching(self)
        self.delivery = Delivery(self, on_captured, on_pin_requested)
        self.scrolling = Scrolling(self, on_scrolling_requested)
        self.webcam = WebcamPhoto(self, on_webcam_requested)
        self._add_parts()
        self._add_chrome(hints_enabled, kind, asked_for)
        # Last, once every piece of chrome exists to react to it. The bar
        # catches up in `showEvent`: this window is not visible yet.
        self.last_region.preselect()

    def _add_parts(self) -> None:
        self.placement = Placement(self)
        self.last_region = LastRegion(self)
        self.hiding = Hiding(self)
        self.destinations = Destinations(self)
        self.ink = Ink(self)
        self.eyedropper = Eyedropper(self)
        self.reframing = Reframing(self)
        self.edgemove = EdgeMove(self)
        self.markpick = MarkPick(self)
        self.region_drag = RegionDrag(self)
        self.pointer = Pointer(self)
        self.keyboard = Keyboard(self)
        self.ink_painter = InkPainter(self)
        self.selection_painter = SelectionPainter(self)
        self.pick_painter = PickPainter(self)
        self.chips = Chips(self)
        self.mode_badge = ModeBadge(self)

    def _add_chrome(self, hints_enabled: bool, kind: str, asked_for: str) -> None:
        """In this order, which is the order the widgets stack in."""
        # The window itself can take keyboard focus -- the buttons over it
        # cannot (see CloseButton) -- so a label the text tool hides hands
        # focus back here. Hiding a focused field is what commits it
        # (`editingFinished`), and with nowhere to hand focus on to, it
        # stayed focused and a callout's body was never committed. Tab
        # focus, not strong: a click must not take focus from a field in
        # the middle of the press that places the next label.
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.showing = Showing(self)
        # The one menu open over this window, whichever chrome it is off.
        self.popups = MenuHost(self)
        self.bar = AnnotateRail(self)
        # Until the window is shown, so that one never shown has no bar
        # painted over it.
        self.bar.hide()
        self.bar_host = BarHost(self)
        self.tools = Tools(self)
        self.tool_options = ToolOptions(self)
        self.chooser = Chooser(self)
        self.choosing = Choosing(self, kind)
        self.menus = BarMenus(self)
        self.watermark = Watermarking(self)
        self.choosing.connect_delay()
        self.bar_host.connect()
        self.notices = Notices(self, hints_enabled, asked_for)
        self.fade = ChromeFade(self)
        self.notices.place()

    # -- what is selected -----------------------------------------------------

    def set_selection(self, rect: QRect | None, outline: QPainterPath | None = None) -> None:
        """Select `rect` (window-local), and have everything follow it. An
        `outline` makes it a freeform selection of that shape within `rect`."""
        chrome_before = self.selection_painter.chrome_region()
        self.selection.place(rect, self.desk.pictured, outline)
        if rect is None:
            # Nothing left for a read still out to hide anything in.
            self.hiding.discard()
        self.bar_host.sync()
        self.choosing.sync()
        if rect is not None:
            self.recording.reframed(rect)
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

    def commit_selection(self, rect: QRect, outline: QPainterPath | None = None) -> None:
        """A selection stops being provisional: the one moment every capture
        mode agrees the user has chosen something.

        Not `set_selection`, which also runs on every move of a live drag.
        Instant finishes the snip from here, and finishing on the first
        pixel of a drag is not what "instant" means.
        """
        self.selection.opened_on_region = False
        self.set_selection(rect, outline)
        if self.chooser.kind == "record":
            self.recording.arm(rect)
            return
        if self.scrolling.is_wanted:
            self.scrolling.hand_over()
            return
        self.hiding.start()
        if self.outcome == "instant":
            # Waits for a Hide sensitive read that is still out, so the
            # snip stays up, saying it is checking, until its boxes are on.
            self.delivery.finish_instantly()

    def absolute_selection(self) -> QRectF | None:
        """The selection in absolute virtual-desktop coordinates.

        Read by `app` when a recording actually starts, rather than the
        rect handed over at commit: the ready stage exists so the region can
        be reframed, and filming the one the user *first* dragged would make
        those handles a lie.
        """
        if self.selection.rect is None:
            return None
        return self.desk.to_absolute_rect(self.selection.rect)

    def to_local_point(self, absolute_point: QPointF) -> QPointF:
        """For the chrome `app` places inside this window."""
        return self.desk.to_local_point(absolute_point)

    def apply_idle_cursor(self) -> None:
        """The pointer when nothing is being dragged, resized or hovered.
        With nothing selected the frozen frame is the target whatever mode is
        showing, so the crosshair is the invitation. The row keeps its own.
        """
        if self.selection.rect is None:
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.unsetCursor()

    # -- the frame ------------------------------------------------------------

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
        self.showing.move_to(frame)
        self.notices.hud.setGeometry(0, 0, self.width(), design.tokens.Metric.HUD_H)
        # Last region is measured against the frame, and this is a new one.
        self.last_region.seed()
        self.set_selection(None)

    def glass_backdrop(self) -> tuple[QImage, QRectF]:
        """What the chrome over this window is glass over (`snipux.glass`):
        the frozen frame's image, and the window-local logical rect it is
        painted across.

        The frame as captured, without its baked-in marks or the scrim: a
        crop of it holds for the whole snip, where one taken from either
        would be retaken with every blur mark committed or every re-frame
        that passed under a bar. docs/design/bars/divergences.md 22.
        """
        return self.desk.frame.image, QRectF(self.rect())

    # -- what app asks -----------------------------------------------------

    @property
    def outcome(self) -> str:
        """What should happen to this snip once it is taken. Always a value:
        the chooser is seeded from Settings, so "the user did not say" and
        "the user chose what Settings says" are the same answer."""
        return self.chooser.after

    @property
    def save_error(self) -> str | None:
        return self.delivery.save_error

    @property
    def counting_down(self) -> bool:
        """Hidden on purpose, waiting out the capture delay."""
        return self.delayed.counting_down

    def set_kind(self, kind: str) -> None:
        """Flip the chooser's stills/record switch from outside: exactly the
        click on it, with everything that follows from one."""
        self.chooser.set_kind(kind)

    def prepare_recording_handoff(self) -> None:
        self.recording.prepare_handoff()

    def show_on_screen(self, screen: QScreen | None) -> None:
        self.showing.show_on(screen)

    def reveal(self) -> None:
        self.showing.reveal()

    def cancel(self) -> None:
        """Discard any ink and close, in the single click a visible button
        gets. Esc's two stages exist so a first press can back out of the ink
        without losing the snip; a control that says "leave now" does not
        get to ask for a second.
        """
        self.ink.empty()
        self.close()

    # -- Qt -------------------------------------------------------------------

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # Every show, not only the first: a delayed snip hides the overlay
        # and maps it again, and the desktop reacts to that as it did to
        # the first.
        platform.current.keep_others_maximised(self)
        if not self.session.active:
            self.session.set_active(False)
            return
        # The ants only cost frames while actually on screen.
        self.selection_painter.ants_timer.start()
        # A selection set before this window was ever shown needs the bar to
        # catch up.
        self.bar_host.sync()
        # Placed again: with nothing selected it follows the pointer, which
        # may have moved between building this window and showing it.
        self.notices.show()
        self.choosing.sync()
        self.hiding.on_shown()
        # A crosshair from the first frame: a drag works before any mode is
        # picked, and the move handler only takes over once the pointer moves.
        self.apply_idle_cursor()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.selection_painter.ants_timer.stop()
        # A window-sized image; not worth holding while nothing shows it.
        self.ink.layers.release_ink_layer()
        self.menus.hide_all()
        self.notices.hide()
        self.chooser.hide()

    def closeEvent(self, event) -> None:
        # Not hideEvent: a delay hides this window and shows it again. Only
        # an actual close means the session is over.
        self.showing.before_close()
        self.tools.remember_last()
        self.hiding.close()
        super().closeEvent(event)
        self.session.dismissed()

    def event(self, event) -> bool:
        # Focus leaving the window takes any release with it.
        if event.type() == QEvent.Type.WindowDeactivate:
            self.pointer.end_drags()
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        target = self.session.key_target()
        if target is not self:
            target.keyPressEvent(event)
        elif not self.keyboard.press(event):
            super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.menus.take_press(event.position()):
            return
        self.pointer.press(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.pointer.move(event):
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self.pointer.release(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.pointer.double_click(event)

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
        self.markpick.paint(painter)
        self.chips.paint(painter)
        self.mode_badge.paint(painter)
        self.eyedropper.paint(painter)
