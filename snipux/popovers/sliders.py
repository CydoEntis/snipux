"""The style popover's sliders and the numbers beside them."""

from __future__ import annotations

import math

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QLabel, QSizePolicy, QSlider, QWidget

from snipux import design


def style_slider(bounds: tuple[int, int], parent: QWidget) -> QSlider:
    """A slider in the spec's look that never takes the keyboard focus: a
    focused slider would keep [ and ] and the swatch keys from the window.
    """
    metric = design.tokens.BarMetric
    slider = QSlider(Qt.Orientation.Horizontal, parent)
    slider.setRange(*bounds)
    slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    slider.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    slider.setCursor(Qt.CursorShape.PointingHandCursor)
    slider.setMouseTracking(True)
    track = design.bar_color("SLIDER_TRACK")
    # A stylesheet counts in whole pixels, so the thumb's overhang either
    # side of the track rounds up, and the thumb is a pixel over the spec's.
    overhang = math.ceil((metric.SLIDER_THUMB - metric.SLIDER_TRACK) / 2)
    thumb = metric.SLIDER_TRACK + 2 * overhang
    slider.setStyleSheet(
        "QSlider { background: transparent; min-height: %dpx; }"
        " QSlider::groove:horizontal { height: %dpx; border-radius: %dpx;"
        " background: rgba(%d, %d, %d, %s); }"
        " QSlider::handle:horizontal { width: %dpx; margin: -%dpx 0;"
        " border-radius: %dpx; background: %s; }"
        % (
            thumb,
            metric.SLIDER_TRACK,
            metric.SLIDER_TRACK // 2,
            track.red(),
            track.green(),
            track.blue(),
            track.alphaF(),
            thumb,
            overhang,
            thumb // 2,
            design.bar_color("SLIDER_THUMB").name(),
        )
    )
    return slider


def style_readout(min_width: int, parent: QWidget) -> QLabel:
    """A slider's mono number, wide enough that the row never reflows as it
    changes.
    """
    readout = QLabel(parent)
    readout.setMinimumWidth(min_width)
    readout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    font = QFont(design.font_families().mono)
    size, weight = design.tokens.BarFont.READOUT
    font.setPixelSize(round(size))
    font.setWeight(QFont.Weight(weight))
    readout.setFont(font)
    readout.setStyleSheet(f"color: {design.bar_color('READOUT_FG').name()};")
    return readout
