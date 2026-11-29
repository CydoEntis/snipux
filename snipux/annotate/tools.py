"""The window's half: the floating bar over an `InkCanvas`, wired up."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QRectF

from .. import output
from ..design import tokens
from ..overlaychrome import Toast
from ..toolbar import FloatingBar
from .hint import ToolHint
from .keys import handle_tool_key
from .menus import BarMenus
from .styling import Styling


class AnnotationTools:
    """The floating bar over a window's `InkCanvas`, for a `WinWindow`.

    Mixed in ahead of `WinWindow`, so that its `eventFilter` sees a press on
    the canvas first. The window makes `_store` and `_canvas`, has an
    `_annotate_button` in its footer, and calls `_build_tools`; it says what
    `_copy_document` copies, how low the tools may reach (`_tools_floor`) and
    what else it floats over the canvas (`_place_overlays`).

    Bound methods are connected throughout, not lambdas: a lambda holding
    this window, kept by a bar this window owns, is a cycle Python cannot
    see into, and the window -- its pictures and all -- would never be freed.
    """

    # -- construction ------------------------------------------------------

    def _build_tools(self) -> None:
        self._bar = FloatingBar(self._canvas, capture_chip=False, trailing="done")
        self._bar.hide()
        self.styling = Styling(self._canvas, self._bar)
        self.hint = ToolHint(
            self._canvas, self._bar, self.styling.popover, floor=self._tools_floor
        )
        self._build_toast()
        self.bar_menus = BarMenus(self._canvas, self._bar, self.styling.popover)
        self._connect_bar()
        self._connect_canvas()
        self._follow_store()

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
        bar.copyRequested.connect(self._copy_document)
        bar.saveRequested.connect(self._stop_annotating)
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
        for signal, slot in (
            (self._bar.undoRequested, self._store.undo),
            (self._bar.redoRequested, self._store.redo),
            (self._bar.clearRequested, self._store.clear),
        ):
            try:
                signal.disconnect()
            except TypeError:
                pass                # nothing connected yet
            signal.connect(slot)
        self._store.changed.connect(self._sync_undo_buttons)
        self._sync_undo_buttons()

    def _sync_undo_buttons(self) -> None:
        """The bar builds Undo and Redo disabled and waits to be told."""
        self._bar.set_undo_enabled(self._store.can_undo)
        self._bar.set_redo_enabled(self._store.can_redo)

    # -- for the window to say --------------------------------------------

    def _copy_document(self) -> None:
        """The bar's Copy."""
        raise NotImplementedError

    def _tools_floor(self) -> float:
        """The lowest the bar and what is under it may reach, in the
        canvas's coordinates."""
        return self._canvas.height()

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
        if not self._bar.isVisible():
            return
        size = self._bar.sizeHint()
        self._bar.setGeometry(
            round((self._canvas.width() - size.width()) / 2),
            round(self._tools_floor())
            - tokens.WinMetric.REVIEW_BAR_BOTTOM
            - size.height(),
            size.width(),
            size.height(),
        )

    # -- drawing, or not -----------------------------------------------------

    def _set_annotating(self, annotating: bool) -> None:
        self._canvas.set_annotating(annotating)
        self._bar.setVisible(annotating)
        self._annotate_button.setText("Done editing" if annotating else "Edit")
        if not annotating:
            self._close_bar_menus()
        elif self._bar.active_tool is None:
            self._bar.select_tool(tokens.SELECT_TOOL)
        self._place_overlays()
        self.hint.sync()

    def _toggle_annotating(self) -> None:
        self._set_annotating(not self._canvas.is_annotating())

    def _stop_annotating(self) -> None:
        self._set_annotating(False)

    # -- what is said ----------------------------------------------------------

    def _on_colour_picked(self, colour: str) -> None:
        output.copy_text_to_clipboard(colour)
        self._show_toast("eyedropper", f"Copied {colour}")

    def _show_toast(self, icon_name: str, text: str) -> None:
        """Confirm an action where the user is looking -- over the image,
        not in a footer line they have no reason to re-read.

        Placed clear of the floating bar rather than at the canvas floor.
        Both want bottom centre, so left to itself the toast landed
        underneath the bar and showed as a dark sliver poking out from it --
        unreadable, and easy to take for a rendering fault rather than a
        message. While editing it sits above the bar and whatever hangs off
        it; otherwise the floor is free and it uses it.
        """
        area = QRectF(self._canvas.rect())
        if self._bar.isVisible():
            highest = min(
                widget.geometry().top()
                for widget in (self._bar, self.styling.popover, self.hint.strip)
                if widget.isVisible()
            )
            area.setBottom(highest - tokens.Metric.TRAY_OFFSET_Y)
        self._toast.show_message(icon_name, text, area)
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
            return not (self._canvas.is_annotating() and self._bar.active_tool)
        return super().eventFilter(watched, event)

    def _handle_tool_key(self, event) -> bool:
        return handle_tool_key(self, event)
