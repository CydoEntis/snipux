"""Chrome that gives way: faded while a tool works under it, and kept clear
of by the loupe."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QPointF, QRectF, QSizeF
from PyQt6.QtWidgets import QGraphicsOpacityEffect, QWidget

from snipux import design
from snipux.overlay import loupe
from snipux.overlay.part import OverlayPart


class ChromeFade(OverlayPart):
    def __init__(self, window):
        super().__init__(window)
        for widget in self._fading():
            widget.installEventFilter(self)

    def rects_to_keep_clear(self) -> list[QRectF]:
        """Every piece of this window's chrome that is showing, window-local --
        the destination menu too, a top-level popup mapped in from global
        coordinates.
        """
        widgets = [
            self.window.bar,
            self.window.tool_hint.strip,
            self.window.notices.toast,
            self.window.tools.style_popover,
            self.window.menus.capture,
            self.window.notices.hud,
            self.window.watermark.menu,
            *self.window.menus.families.values(),
        ]
        rects = [QRectF(widget.geometry()) for widget in widgets if widget.isVisible()]
        menu = self.window.destinations.menu
        try:
            if menu is not None and menu.isVisible():
                top_left = self.window.mapFromGlobal(menu.geometry().topLeft())
                rects.append(QRectF(QPointF(top_left), QSizeF(menu.size())))
        except RuntimeError:
            # Its C++ side is already gone once it has closed.
            pass
        return rects

    def _working_rects(self) -> list[QRectF]:
        """What the tool in hand is working on right now, window-local: the spot,
        loupe and chip of an eyedropper over the selection; the pointer's
        neighbourhood during a stroke or a sweep. Empty when none is.
        """
        cursor = self.window.placement.cursor_pos
        if cursor is None:
            return []
        reach = design.tokens.BarMetric.WORKING_REACH
        if self.window.ink.in_progress is not None or self.window.ink.erasing:
            return [QRectF(cursor.x() - reach, cursor.y() - reach, 2 * reach, 2 * reach)]
        if self.window.eyedropper.active and self.window.eyedropper.is_over(cursor):
            # At least the pixels the loupe magnifies, and never less room
            # than a stroke gets.
            half = max(loupe.LOUPE_SOURCE_LOGICAL_SIZE / 2, reach)
            spot = QRectF(cursor.x() - half, cursor.y() - half, 2 * half, 2 * half)
            box, readout = self.window.eyedropper.rects(cursor)
            return [spot, box, readout]
        return []

    def _fading(self) -> tuple[QWidget, ...]:
        return (self.window.bar, self.window.tool_hint.strip)

    def sync(self) -> None:
        """Fade the bar and the tool hint while a tool works under them.

        Faded, not hidden: they stay where the hand expects them, and the
        pointer reaching one brings it straight back, so it is never faded while
        being clicked.
        """
        working = self._working_rects()
        dragging = self.window.pointer._dragging()
        for widget in self._fading():
            faded = (
                bool(working)
                and widget.isVisible()
                and not self.window.bar.is_dragging
                and not (not dragging and widget.underMouse())
                and any(QRectF(widget.geometry()).intersects(rect) for rect in working)
            )
            self._set_faded(widget, faded)

    def _set_faded(self, widget: QWidget, faded: bool) -> None:
        # The effect is only attached while faded: an opacity effect renders
        # its widget through an offscreen pixmap, which the bar has no reason
        # to pay for the rest of the time. Opacity, not alpha, on purpose --
        # the glass behind the fill has to fade with the icons, or an opaque
        # slab of blur would still cover what the tool is working on.
        effect = widget.graphicsEffect()
        if faded:
            if not isinstance(effect, QGraphicsOpacityEffect):
                effect = QGraphicsOpacityEffect(widget)
                widget.setGraphicsEffect(effect)
            effect.setOpacity(design.tokens.BarMetric.WORKING_OPACITY)
        elif effect is not None:
            widget.setGraphicsEffect(None)

    def is_faded(self, widget: QWidget) -> bool:
        return isinstance(widget.graphicsEffect(), QGraphicsOpacityEffect)

    def eventFilter(self, watched, event) -> bool:
        # The overlay gets no moves while the pointer is over a child, so
        # reaching the bar or the hint is where their fade has to end.
        if event.type() == QEvent.Type.Enter and watched in self._fading():
            self._set_faded(watched, False)
        return super().eventFilter(watched, event)
