"""The picture at the top of a tour page: a big icon on a soft glow, with the
keys to press under it -- or, for the tray's page, the tray menu itself.

All painted, from the app's own icons: no image files to ship or keep in
step with the accent. Every position here is in this widget's logical
pixels.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QRadialGradient
from PySide6.QtWidgets import QSizePolicy, QWidget

from snipux import design
from snipux.design import tokens
from snipux.winchrome import mono_font, ui_font

from .pages import Page

ART_H = 172
_STAGE_RADIUS = 12
_DISC = 76              # the circle the icon sits in
_GLYPH = 38
_CAP_H = 32
_CAP_MIN_W = 34
_CAP_PAD = 11           # either side of a cap's word
_CAP_GAP = 8
_CAP_RADIUS = 7
_CAP_DEPTH = 3          # the darker edge under a cap that makes it a key
_ICON_TO_CAPS = 16
_MENU_W = 236
_MENU_ROW_H = 27
_MENU_PAD = 6


def _accent(alpha: float) -> QColor:
    # Read at paint time: the user's accent may have changed since import.
    colour = QColor(tokens.Color.ACCENT)
    colour.setAlphaF(alpha)
    return colour


class PageArt(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.page: Page | None = None
        self.setFixedHeight(ART_H)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(_MENU_W + 80, ART_H)

    def show_page(self, page: Page) -> None:
        self.page = page
        self.update()

    # -- where things go ---------------------------------------------------

    def disc_rect(self) -> QRectF:
        caps = _ICON_TO_CAPS + _CAP_H if self.page is not None and self.page.keys else 0
        top = (self.height() - _DISC - caps) / 2
        return QRectF((self.width() - _DISC) / 2, top, _DISC, _DISC)

    def key_cap_rects(self) -> list[QRectF]:
        if self.page is None or not self.page.keys:
            return []
        metrics = QFontMetricsF(_cap_font())
        widths = [
            max(_CAP_MIN_W, metrics.horizontalAdvance(key) + 2 * _CAP_PAD)
            for key in self.page.keys
        ]
        left = (self.width() - sum(widths) - _CAP_GAP * (len(widths) - 1)) / 2
        top = self.disc_rect().bottom() + _ICON_TO_CAPS
        rects = []
        for width in widths:
            rects.append(QRectF(left, top, width, _CAP_H))
            left += width + _CAP_GAP
        return rects

    def menu_rect(self) -> QRectF:
        rows = len(self.page.menu) if self.page is not None else 0
        height = rows * _MENU_ROW_H + 2 * _MENU_PAD
        return QRectF((self.width() - _MENU_W) / 2, (self.height() - height) / 2, _MENU_W, height)

    # -- painting ----------------------------------------------------------

    def paintEvent(self, event) -> None:
        if self.page is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_stage(painter)
        if self.page.menu:
            self._paint_menu(painter)
        else:
            self._paint_disc(painter)
            self._paint_caps(painter)
        painter.end()

    def _paint_stage(self, painter: QPainter) -> None:
        stage = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        glow = QRadialGradient(stage.center(), stage.width() * 0.45)
        glow.setColorAt(0.0, _accent(0.16))
        glow.setColorAt(1.0, _accent(0.0))
        painter.setPen(QColor(tokens.Win.SEPARATOR))
        painter.setBrush(QColor(tokens.Win.CHROME_BG))
        painter.drawRoundedRect(stage, _STAGE_RADIUS, _STAGE_RADIUS)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawRoundedRect(stage, _STAGE_RADIUS, _STAGE_RADIUS)

    def _paint_disc(self, painter: QPainter) -> None:
        disc = self.disc_rect()
        painter.setPen(_accent(0.40))
        painter.setBrush(_accent(0.12))
        painter.drawEllipse(disc)
        glyph = QRectF(0, 0, _GLYPH, _GLYPH)
        glyph.moveCenter(disc.center())
        design.paint_icon(painter, self.page.icon, tokens.Color.ACCENT, glyph)

    def _paint_caps(self, painter: QPainter) -> None:
        win = tokens.Win
        painter.setFont(_cap_font())
        for key, cap in zip(self.page.keys, self.key_cap_rects()):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(win.WINDOW_BG))
            painter.drawRoundedRect(cap.translated(0, _CAP_DEPTH), _CAP_RADIUS, _CAP_RADIUS)
            painter.setPen(QColor(win.CONTROL_BORDER_HOVER))
            painter.setBrush(QColor(win.CONTROL_BG))
            painter.drawRoundedRect(cap, _CAP_RADIUS, _CAP_RADIUS)
            painter.setPen(QColor(win.TEXT_PRIMARY))
            painter.drawText(cap, Qt.AlignmentFlag.AlignCenter, key)

    def _paint_menu(self, painter: QPainter) -> None:
        win = tokens.Win
        menu = self.menu_rect()
        painter.setPen(QColor(win.CONTROL_BORDER))
        painter.setBrush(QColor(win.WINDOW_BG))
        painter.drawRoundedRect(menu, _CAP_RADIUS + 2, _CAP_RADIUS + 2)
        painter.setFont(ui_font(12.5, 500))
        for index, row in enumerate(self.page.menu):
            line = QRectF(
                menu.left() + _MENU_PAD, menu.top() + _MENU_PAD + index * _MENU_ROW_H,
                menu.width() - 2 * _MENU_PAD, _MENU_ROW_H,
            )
            self._paint_menu_row(painter, line, row, chosen=index == 0)

    def _paint_menu_row(self, painter: QPainter, line: QRectF, words: str, chosen: bool) -> None:
        if chosen:
            # One row lit, as under a pointer, so it reads as a menu in use.
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_accent(0.16))
            painter.drawRoundedRect(line, 6, 6)
        dot = QPointF(line.left() + 12, line.center().y())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_accent(1.0) if chosen else QColor(tokens.Win.ICON_IDLE))
        painter.drawEllipse(dot, 2.5, 2.5)
        painter.setPen(QColor(tokens.Win.TEXT_PRIMARY if chosen else tokens.Win.TEXT_SECONDARY))
        painter.drawText(
            line.adjusted(24, 0, -8, 0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, words,
        )


def _cap_font():
    return mono_font(13, 600)
