"""The window's half: the rail over an image editor's canvas, wired up.

`AnnotationTools` with the rail where the floating bar was. Crop, the toast,
the store and the keys are its own.
"""

from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QRectF
from PySide6.QtGui import QColor

from ... import setup_desktop
from ...annotate import AnnotationTools
from ...i18n import tr
from . import spec
from .moremenu import MoreMenu
from .rail import ToolRail
from .styling import RailStyling

# The rail's gap from the foot of the canvas, the picture's gap above the
# rail, and its gap from the top.
_RAIL_FOOT = 18
_ABOVE_RAIL = 24
_TOP = 24


def _as_hex(colour: str) -> str:
    """The eyedropper gives "#rrggbb", or "rgb(r, g, b)" with Shift."""
    if colour.startswith("#"):
        return colour
    return QColor(*(int(part) for part in re.findall(r"\d+", colour)[:3])).name()


class EditorTools(AnnotationTools):
    def _build_tools(self) -> None:
        self._bar = ToolRail(self._canvas)
        self._bar.hide()
        self.styling = RailStyling(self._canvas, self._bar, self._canvas.styles)
        self.more = MoreMenu(self._canvas)
        # The tool and mark the eyedropper goes back to.
        self._before_picking = (spec.SELECT, None)
        self._build_crop()
        self._build_toast()
        self._connect_bar()
        self._connect_canvas()
        self._followed = None
        self._follow_store()

    def _connect_bar(self) -> None:
        self._bar.toolSelected.connect(self._on_tool_selected)
        self._bar.toolRequested.connect(self._on_tool_requested)
        self._bar.moreRequested.connect(self._toggle_more)
        self.more.chosen.connect(self._on_more)
        self.styling.popover.eyedropRequested.connect(self._toggle_picking)

    def _follow_store(self) -> None:
        super()._follow_store()
        self._store.changed.connect(self._on_marks_changed)

    def _on_marks_changed(self) -> None:
        # Clear all marks is only a button while there are some.
        self.styling.refresh()

    # -- picking a tool ------------------------------------------------------

    def _on_tool_requested(self, tool: str, by_click: bool) -> None:
        """A tool's button or key. The tool in hand, clicked again, puts its
        pop-up away or brings it back."""
        self._close_more()
        if tool == spec.EYEDROPPER:
            self._toggle_picking()
            return
        if tool != self._bar.active_tool:
            self._bar.select_tool(tool)
        elif by_click and self.styling.is_open():
            self.styling.close()
            return
        self.styling.open()

    def _on_tool_selected(self, tool: str) -> None:
        self._canvas.set_tool(tool)
        self._close_more()
        self.styling.follow_tool()

    def _follow_selection(self) -> None:
        self.styling.follow_selection()

    # -- the eyedropper -------------------------------------------------------

    def _toggle_picking(self) -> None:
        """The next click on the picture takes that pixel's colour."""
        if self._bar.active_tool == spec.EYEDROPPER:
            self._bar.select_tool(self._before_picking[0])
            return
        self._before_picking = (self._bar.active_tool, self._canvas.selected)
        self._bar.select_tool(spec.EYEDROPPER)
        self._show_toast("eyedropper", tr("Click the picture to pick a color"))

    def _on_colour_picked(self, colour: str) -> None:
        tool, mark = self._before_picking
        self._before_picking = (spec.SELECT, None)
        picked = _as_hex(colour)
        self.styling.styles.remember_colour(picked)
        self._bar.select_tool(tool)
        if mark is not None and self._store.index_of(mark) >= 0:
            self._canvas.selection.select(mark)
        if tool in spec.COLOURED or self._canvas.selected is not None:
            self.styling.pick_colour(picked)
        else:
            # From Move or a tool with no colour: for whatever draws next.
            self.styling.styles.update("pen", colour=picked)
        super()._on_colour_picked(colour)

    # -- the ⋯ menu ------------------------------------------------------------

    def _toggle_more(self) -> None:
        if not self.more.isHidden():
            self._close_more()
            return
        self.styling.close()
        self.more.open_over(
            self._bar.geometry(),
            can_redo=self._bar.can_redo,
            dashed=self.styling.is_dashed,
            snapping=self.styling.is_snapping,
        )
        self._bar.more_button.set_on(True)

    def _close_more(self) -> None:
        self.more.hide()
        self._bar.more_button.set_on(False)

    def _on_more(self, name: str) -> None:
        self._close_more()
        if name == "crop":
            self._bar.cropRequested.emit()
        elif name == "redo":
            self._bar.redoRequested.emit()
        elif name == "dashed":
            self.styling.toggle_dash()
        elif name == "snap":
            self.styling.toggle_snap()
        else:
            self._on_tool_requested(name, False)

    def _close_bar_menus(self) -> bool:
        was_open = self.styling.is_open() or not self.more.isHidden()
        self.styling.close()
        self._close_more()
        return was_open

    def _hide_menus(self) -> None:
        # A resize can arrive before the tools are built.
        if hasattr(self, "more"):
            self._close_bar_menus()

    # -- where it all goes -----------------------------------------------------

    def _place_bar(self) -> None:
        floor = self._tools_floor()
        for bar in (self._bar, self.crop_bar):
            size = bar.sizeHint()
            bar.setGeometry(
                round((self._canvas.width() - size.width()) / 2),
                round(floor) - _RAIL_FOOT - size.height(),
                size.width(),
                size.height(),
            )
        if self.styling.is_open():
            self.styling.place()
        self._canvas.set_clearance(
            _TOP,
            self._canvas.height() - floor + _RAIL_FOOT
            + self._bar.sizeHint().height() + _ABOVE_RAIL,
        )

    def _set_annotating(self, annotating: bool) -> None:
        self._canvas.set_annotating(annotating)
        self._bar.setVisible(annotating)
        if not annotating:
            self._close_bar_menus()
        elif self._bar.active_tool is None:
            self._bar.select_tool(spec.SELECT)
        self._place_overlays()

    def _show_toast(self, icon_name: str, text: str) -> None:
        """Clear of the rail and of whatever is open above it."""
        area = QRectF(self._canvas.rect())
        floor = self._tools_floor()
        for widget in (self._bar, self.crop_bar, self.styling.popover, self.more):
            if not widget.isHidden():
                floor = min(floor, widget.geometry().top())
        area.setBottom(floor)
        self._toast.show_message(
            icon_name, text, area, place=setup_desktop.load_toast_place()
        )
        self._toast.raise_()

    # -- input -----------------------------------------------------------------

    def eventFilter(self, watched, event) -> bool:
        # The type first: the window's own chrome installs filters before
        # this window has a canvas to compare against.
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress and watched is getattr(self, "_canvas", None):
            # The press goes on to the picture: it draws, or selects.
            self._close_bar_menus()
        elif kind == QEvent.Type.MouseButtonRelease and watched is getattr(self, "_canvas", None):
            # A click on the mark already selected brings its pop-up back.
            if self._canvas.is_selecting() and self._canvas.selected is not None:
                self.styling.open()
        return super().eventFilter(watched, event)
