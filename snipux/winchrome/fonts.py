"""The two faces the windows are set in."""

from __future__ import annotations

from PyQt6.QtGui import QFont

from .. import design


def _ui_font(size: float, weight: int) -> QFont:
    font = QFont(design.font_families().ui)
    font.setPixelSize(round(size))
    font.setWeight(QFont.Weight(weight))
    return font


def _mono_font(size: float, weight: int = 400) -> QFont:
    font = QFont(design.font_families().mono)
    font.setPixelSize(round(size))
    font.setWeight(QFont.Weight(weight))
    return font
