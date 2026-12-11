"""The watermark on a light ground and on a dark one: a colour only means
something against what it will land on, and a watermark lands on both."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QVBoxLayout, QWidget

from ....design import tokens
from ....i18n import tr
from ....shapes import Watermark
from ... import kit
from ...kit import palette

_TILE_H = 96
_RADIUS = 8


class _Tile(QWidget):
    def __init__(self, ground: str, mark: Callable[[], Watermark | None], name: str):
        super().__init__()
        self._ground = ground
        self._mark = mark
        self.setFixedHeight(_TILE_H)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(name)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect())
        painter.setBrush(QColor(self._ground))
        painter.setPen(QPen(QColor(palette.LINE_SOFT), 1))
        painter.drawRoundedRect(area.adjusted(0.5, 0.5, -0.5, -0.5), _RADIUS, _RADIUS)
        mark = self._mark()
        if mark is not None:
            mark.paint(painter, area)
        painter.end()


class WatermarkPreview(QWidget):
    """`mark` is asked what to paint each time; None paints nothing."""

    def __init__(self, mark: Callable[[], Watermark | None]):
        super().__init__()
        self.tiles = [
            _Tile(tokens.WatermarkColor.PREVIEW_LIGHT, mark, tr("Preview on a light snip")),
            _Tile(tokens.WatermarkColor.PREVIEW_DARK, mark, tr("Preview on a dark snip")),
        ]
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        for tile in self.tiles:
            column.addWidget(tile)
        metric = tokens.WatermarkMetric
        column.addWidget(
            kit.description(
                tr(
                    "Sized to the snip: {share}% of its shorter side, {low}–{high} px "
                    "tall. Opacity is set from the stills bar.",
                    share=round(metric.MARK_H_SHARE * 100),
                    low=metric.MARK_H_MIN, high=metric.MARK_H_MAX,
                )
            )
        )
        column.addStretch()

    def refresh(self) -> None:
        for tile in self.tiles:
            tile.update()
