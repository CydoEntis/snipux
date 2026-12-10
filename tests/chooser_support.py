"""Pressing, hovering and reading the pixels of a chooser built on its own.
For the test_chooser_*.py files, whose fixtures are here too.

Every size here is logical. `grab()` returns physical pixels, so a correct
42px row grabs 63px tall at a scale factor of 1.5: compare
`grab().deviceIndependentSize()`, never `grab().height()`.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QSizeF, Qt
from PySide6.QtGui import QColor, QEnterEvent, QFontMetricsF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux.chooser.painting import chooser_font
from snipux.design import tokens

METRIC = tokens.BarMetric
FONT = tokens.BarFont


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # PySide6 needs a live QApplication to construct any QWidget, even
    # offscreen -- matching the convention in test_overlay.py/test_design.py.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture(autouse=True)
def _no_windows_left_behind():
    # A chooser built without a parent puts its row, pill and tab up as
    # windows of their own, and an open menu is a popup, which takes every
    # mouse event in the process. Left open, either one swallows the
    # synthetic input of whichever test runs next.
    yield
    for widget in QApplication.topLevelWidgets():
        if widget.isVisible():
            widget.close()


def centre(widget):
    return QPoint(widget.width() // 2, widget.height() // 2)


def click(widget):
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=centre(widget))


def hover(widget, hovered=True):
    # Sent straight to the widget: a synthesised hover goes to whatever the
    # platform thinks is under the pointer, which offscreen is nothing here.
    if hovered:
        point = QPointF(1, 1)
        QApplication.sendEvent(widget, QEnterEvent(point, point, point))
    else:
        QApplication.sendEvent(widget, QEvent(QEvent.Type.Leave))


def near(image, hex_colour, tolerance=28):
    """Whether any pixel of `image` is within `tolerance` of `hex_colour` on
    every channel. A glyph's antialiased stroke seldom lands exactly on it."""
    target = QColor(hex_colour)
    for y in range(image.height()):
        for x in range(image.width()):
            pixel = image.pixelColor(x, y)
            if (
                abs(pixel.red() - target.red()) <= tolerance
                and abs(pixel.green() - target.green()) <= tolerance
                and abs(pixel.blue() - target.blue()) <= tolerance
            ):
                return True
    return False


def every_mode_available(chooser):
    chooser.set_browser_available(True)
    chooser.set_active_window_available(True)
    chooser.set_scroll_available(True)
    chooser.set_last_region(QSizeF(640, 480))


def expected_row_width(label, delay="", hide=True):
    """`hide` now means "one flag beside Delay" -- Hide sensitive on the
    stills side, Record the pointer on the record side. The two are the same
    width and only one is ever shown, so the row measures the same either
    way.

    The width comes from the tokens and the measured text, worked out apart
    from the widget's own arithmetic. The label is measured in the face that
    resolves here, since IBM Plex is not bundled (#63).
    """
    chip = (
        2 * METRIC.BORDER + METRIC.CHIP_PAD_L + METRIC.CHIP_ICON + METRIC.CHIP_GAP
        + QFontMetricsF(chooser_font(FONT.CHIP)).horizontalAdvance(label)
        + METRIC.CHIP_GAP + METRIC.CHEVRON + METRIC.CHIP_PAD_R
    )
    delay_flag = 2 * METRIC.FLAG_PAD_H + METRIC.ICON
    if delay:
        delay_flag += METRIC.FLAG_GAP + QFontMetricsF(
            chooser_font(FONT.DELAY, mono=True)
        ).horizontalAdvance(delay)
    flags = 2 * METRIC.WELL_PAD + delay_flag
    if hide:
        flags += METRIC.BTN + METRIC.WELL_GAP
    kinds = 2 * METRIC.WELL_PAD + 2 * METRIC.BTN + METRIC.WELL_GAP
    divider = 2 * METRIC.DIVIDER_MARGIN + 1
    return (
        2 * (METRIC.BORDER + METRIC.PAD)
        + kinds + chip + divider + METRIC.BTN + flags
        + 4 * METRIC.GAP
    )


def brightest(image, x0, x1):
    return max(
        image.pixelColor(x, y).lightness()
        for x in range(max(0, x0), min(image.width(), x1))
        for y in range(image.height())
    )
