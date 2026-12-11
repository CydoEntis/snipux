"""The label by the selection naming the capture mode."""

import pytest
from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtTest import QTest

from snipux import setup_desktop
from tests.test_overlay_switching import REGION, _drag, _overlay

SELECTION = QRect(200, 200, 400, 250)


def _badge(spot):
    setup_desktop.save_mode_badge(spot)
    overlay, _app = _overlay()
    overlay.set_selection(SELECTION)
    return overlay, overlay.mode_badge.rect()


@pytest.mark.parametrize("spot", ["top_left", "top_centre"])
def test_a_top_spot_sits_above_the_selection_clear_of_the_other_chips(spot):
    overlay, rect = _badge(spot)

    assert rect.bottom() <= SELECTION.top()
    assert not any(rect.intersects(chip) for chip in overlay.chips.rects())


@pytest.mark.parametrize("spot", ["bottom_left", "bottom_right"])
def test_a_bottom_spot_sits_at_the_foot_of_the_selection_clear_of_the_bar(spot):
    overlay, rect = _badge(spot)

    assert rect.center().y() > QRectF(SELECTION).center().y()
    assert not rect.intersects(QRectF(overlay.bar.geometry()))


def test_off_shows_nothing():
    _overlay_, rect = _badge("off")

    assert rect is None


def test_space_swaps_it_for_the_capture_bar():
    overlay, _app = _overlay()
    _drag(overlay, *REGION)

    QTest.keyClick(overlay, Qt.Key.Key_Space)

    assert overlay.mode_badge.rect() is None


def test_an_unknown_stored_spot_reads_as_the_default():
    setup_desktop.save_mode_badge("sideways")

    assert setup_desktop.load_mode_badge() == "top_left"
