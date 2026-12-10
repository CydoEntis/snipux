"""The running session's watermark, and the overlay's controls for it."""

from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage, QPainter

from snipux.overlay.part import OverlayPart
from snipux.shapes import Watermark
from snipux.watermark import (
    WatermarkChoice,
    WatermarkMenu,
    watermark_content,
    watermark_text_style,
)

# The module's rather than a window's: every snip builds a new
# `OverlayWindow`, and this is what outlives them.
watermark_session = WatermarkChoice()


class Watermarking(OverlayPart):
    def __init__(self, window):
        super().__init__(window)
        self.menu = WatermarkMenu(window)
        self.menu.hide()
        self.menu.cornerPicked.connect(self._on_corner)
        self.menu.opacityChanged.connect(self._on_opacity)
        window.bar.watermarkToggled.connect(self.toggle)
        window.bar.watermarkMenuRequested.connect(self.toggle_menu)
        # What the mark is comes from Settings, read once per snip; a value
        # that cannot be used greys the slot with the reason and never stops
        # the capture.
        self._content, unavailable = watermark_content()
        self._style = watermark_text_style()
        window.bar.set_watermark_unavailable(unavailable)
        self._sync()

    def _is_on(self) -> bool:
        """Whether this snip is stamped: switched on for the session, with
        something in Settings to stamp."""
        return watermark_session.enabled and self._content is not None

    def _sync(self) -> None:
        self.window.bar.set_watermark_on(self._is_on())
        self.menu.set_corner(watermark_session.corner)
        self.menu.set_opacity(watermark_session.opacity)
        self.window.update()

    def toggle(self) -> None:
        """For this snip and every one after it this session."""
        self.window.menus.close()
        watermark_session.enabled = not watermark_session.enabled
        self._sync()

    def toggle_menu(self) -> None:
        window = self.window
        menu = self.menu
        # Hidden, not visible: see `menus.toggle_family`.
        if not menu.isHidden():
            menu.hide()
            window.tool_hint.sync()
            return
        window.menus.close()
        self._sync()
        bar = window.bar
        menu.reposition(
            bar.watermark_rect(window), bar.geometry(), window.placement.bar_bounds()
        )
        menu.show()
        menu.raise_()
        window.tool_hint.sync()

    def _on_corner(self, corner: str) -> None:
        watermark_session.corner = corner
        self.window.update()

    def _on_opacity(self, opacity: int) -> None:
        watermark_session.opacity = opacity
        self.window.update()

    def mark(self) -> Watermark | None:
        """The mark this snip is stamped with, or None while the watermark is off
        or there is nothing to stamp.
        """
        if not self._is_on():
            return None
        content = self._content
        return Watermark(
            corner=watermark_session.corner,
            opacity=watermark_session.opacity,
            text=content if isinstance(content, str) else "",
            image=content if isinstance(content, QImage) else None,
            color=self._style.color,
            font_family=self._style.font_family,
            backing=self._style.backing,
        )

    def paint(self, painter: QPainter) -> None:
        """The live preview: exactly the mark the export stamps, above every other
        and inside the selection.

        Its lengths go on at 1:1, as every mark's do, and the window's device
        makes them physical; the frame's ratio is only for an image's cap at its
        own pixels, which the export counts in frame pixels too. Not while a
        recording is being framed: the watermark belongs to stills.
        """
        window = self.window
        if window.chooser.kind == "record" or window.recording.armed:
            return
        mark = self.mark()
        if mark is None:
            return
        selection = QRectF(window.selection.rect)
        scale_x, scale_y = window.desk.frame_scale(window.rect())
        painter.save()
        painter.setClipRect(selection)
        mark.paint(painter, selection, 1.0, (scale_x + scale_y) / 2)
        painter.restore()
