"""The window's half: the floating bar over an `InkCanvas`, wired up."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRectF

from .. import output, setup_desktop
from ..design import tokens
from ..overlaychrome import Toast
from ..toolbar import FloatingBar
from .crop import CropBar, CropMode
from .hint import ToolHint
from .keys import handle_tool_key
from .menus import BarMenus
from .styling import Styling
from ..i18n import tr


class AnnotationTools:
    """The floating bar over a window's `InkCanvas`, for a `WinWindow`.

    Mixed in ahead of `WinWindow`, so that its `eventFilter` sees a press on
    the canvas first. The window makes `_store` and `_canvas`, and calls
    `_build_tools`; it says what `_copy_document` copies, what else it floats
    over the canvas (`_place_overlays`), where that begins (`_tools_floor`)
    and what a crop has to wait for (`_make_way_for_crop`).

    The tools are out for as long as there is a picture, except while it is
    being cropped: then the crop's own bar is in their place.

    Bound methods are connected throughout, not lambdas: a lambda holding
    this window, kept by a bar this window owns, is a cycle Python cannot
    see into, and the window -- its pictures and all -- would never be freed.
    """

    # -- construction ------------------------------------------------------

    def _build_tools(self) -> None:
        self._bar = FloatingBar(self._canvas, capture_chip=False, trailing="crop")
        self._bar.hide()
        self.styling = Styling(self._canvas, self._bar)
        self.hint = ToolHint(self._canvas, self._bar, self.styling.popover)
        self._build_crop()
        self._build_toast()
        self.bar_menus = BarMenus(
            self._canvas, self._bar, self.styling.popover, self.styling.styles
        )
        self._connect_bar()
        self._connect_canvas()
        self._followed = None
        self._follow_store()

    def _build_crop(self) -> None:
        self.crop_bar = CropBar(self._canvas)
        self.crop_bar.hide()
        self.crop_mode = CropMode(self._canvas.crop, self.crop_bar, self)
        self._bar.cropRequested.connect(self.crop_mode.begin)
        self._canvas.crop.dragged.connect(self._place_bar)
        self.crop_mode.starting.connect(self._make_way_for_crop)
        self.crop_mode.switched.connect(self._on_crop_switched)

    def _build_toast(self) -> None:
        # The same toast the overlay uses: a word changed in the footer is
        # not where anyone is looking when they press a button up here.
        self._toast = Toast(self._canvas)
        self._toast.hide()

    def _connect_bar(self) -> None:
        bar = self._bar
        bar.toolSelected.connect(self._on_tool_selected)
        bar.toolPicked.connect(self.bar_menus.on_tool_picked)
        bar.familyMenuRequested.connect(self.bar_menus.toggle_family)
        bar.styleRequested.connect(self._toggle_style)
        bar.toolHovered.connect(self.hint.preview_tool)
        bar.controlHovered.connect(self.hint.preview_control)
        bar.toolUnhovered.connect(self.hint.sync)
        self.styling.popover.openChanged.connect(self._on_style_open_changed)

    def _connect_canvas(self) -> None:
        self._canvas.selectionChanged.connect(self._follow_selection)
        self._canvas.colourPicked.connect(self._on_colour_picked)
        # A press on the picture closes an open menu, and draws as well when
        # a tool is armed, as on the overlay. The canvas knows nothing of
        # the bar's menus, so the window watches its presses for it.
        self._canvas.installEventFilter(self)

    def _follow_store(self) -> None:
        """Point the bar at `_store`, now or after it has been replaced."""
        for signal, name in (
            (self._bar.undoRequested, "undo"),
            (self._bar.redoRequested, "redo"),
            (self._bar.clearRequested, "clear"),
        ):
            if self._followed is not None:
                signal.disconnect(getattr(self._followed, name))
            signal.connect(getattr(self._store, name))
        self._followed = self._store
        self._store.changed.connect(self._sync_undo_buttons)
        self._sync_undo_buttons()

    def _sync_undo_buttons(self) -> None:
        """The bar builds Undo and Redo disabled and waits to be told."""
        self._bar.set_undo_enabled(self._store.can_undo)
        self._bar.set_redo_enabled(self._store.can_redo)

    # -- for the window to say --------------------------------------------

    def _copy_document(self) -> None:
        """Ctrl+C."""
        raise NotImplementedError

    def _save_document(self) -> None:
        """Ctrl+S."""
        raise NotImplementedError

    def _tools_floor(self) -> float:
        """Where what is at the bottom of the canvas begins."""
        return self._canvas.height()

    def _make_way_for_crop(self) -> None:
        """A crop is about to be set."""
        self._close_bar_menus()

    # -- the bar -----------------------------------------------------------

    def _on_tool_selected(self, tool: str) -> None:
        self._canvas.set_tool(tool)
        self.bar_menus.hide_families()
        self.styling.follow_tool(tool)
        self.hint.sync()

    def _follow_selection(self) -> None:
        self.styling.follow_selection()

    def _toggle_style(self) -> None:
        """The style dot: open the popover for what it styles, or close it."""
        if self.styling.is_open():
            self.styling.close()
        elif self.styling.can_open():
            self._close_bar_menus()
            self.styling.open()

    def _on_style_open_changed(self, open_: bool) -> None:
        self._bar.set_style_open(open_)
        self.hint.sync()

    def _close_bar_menus(self) -> bool:
        return self.bar_menus.close()

    def _hide_menus(self) -> None:
        """A menu is anchored to where its slot was, and the bar is moving."""
        # A resize can arrive before the tools are built.
        if hasattr(self, "bar_menus"):
            self.bar_menus.hide_families()
            self.styling.close()

    def _place_bar(self) -> None:
        for bar in (self._bar, self.crop_bar):
            size = bar.sizeHint()
            bar.setGeometry(
                round((self._canvas.width() - size.width()) / 2),
                tokens.WinMetric.REVIEW_BAR_TOP,
                size.width(),
                size.height(),
            )
        self._canvas.set_clearance(
            self.hint.bottom + tokens.WinMetric.REVIEW_BAR_GAP,
            self._canvas.height() - self._tools_floor()
            + tokens.WinMetric.REVIEW_BAR_GAP,
        )

    # -- drawing, or not -----------------------------------------------------

    def _set_annotating(self, annotating: bool) -> None:
        self._canvas.set_annotating(annotating)
        self._bar.setVisible(annotating)
        if not annotating:
            self._close_bar_menus()
        elif self._bar.active_tool is None:
            self._bar.select_tool(tokens.SELECT_TOOL)
        self._place_overlays()
        self.hint.sync()

    def _on_crop_switched(self) -> None:
        cropping = self._canvas.crop.is_active()
        self.crop_bar.setVisible(cropping)
        self._set_annotating(not cropping)

    def _put_tools_away(self) -> None:
        """There is no picture to use them on."""
        self.crop_mode.cancel()
        self._set_annotating(False)

    # -- what is said ----------------------------------------------------------

    def _on_colour_picked(self, colour: str) -> None:
        output.copy_text_to_clipboard(colour)
        self._show_toast("eyedropper", tr("Copied {colour}", colour=colour))

    def _show_toast(self, icon_name: str, text: str) -> None:
        """Confirm an action where the user is looking -- over the image,
        not in a footer line they have no reason to re-read -- and clear of
        what is at the bottom of it and of an open menu."""
        area = QRectF(self._canvas.rect())
        area.setBottom(self._tools_floor())
        self._toast.show_message(
            icon_name, text, area, place=setup_desktop.load_toast_place()
        )
        self._toast.raise_()

    # -- input -----------------------------------------------------------------

    def eventFilter(self, watched, event) -> bool:
        # The type first: the window's own chrome installs filters before
        # this window has a canvas to compare against.
        if (
            event.type() == QEvent.Type.MouseButtonPress
            and watched is getattr(self, "_canvas", None)
            and self._close_bar_menus()
        ):
            self._canvas.end_drag()
            # With a tool armed the press is the next mark, and closing the
            # menu is incidental to it.
            return not self._canvas.is_annotating() or self._canvas.is_selecting()
        return super().eventFilter(watched, event)

    def _handle_tool_key(self, event) -> bool:
        return handle_tool_key(self, event)
