"""The tool options panel both rails show, on its own."""

import pytest
from PySide6.QtCore import QRect, QRectF
from PySide6.QtWidgets import QWidget

from snipux.popovers.options import Palette, PopupState, Size, ToolPopup

from review_support import qapp  # noqa: F401

PALETTE = Palette((("#ff0000", "Red"), ("#00ff00", "Green")))
BAR = QRect(100, 300, 400, 40)
BOUNDS = QRectF(0, 0, 800, 600)


@pytest.fixture
def panel():
    host = QWidget()
    host.resize(800, 600)
    made = ToolPopup(host, PALETTE)
    made.set_state(PopupState(tool="rect", fill="outline", dash="solid", colour="#ff0000",
                              size=Size("stroke", "Thickness", 1, 20, 4), value=4))
    yield made
    host.deleteLater()


@pytest.mark.parametrize("side", ["up", "down"])
def test_it_sits_beside_the_bar_with_its_caret_toward_it(panel, side):
    panel.place(QRect(200, 304, 32, 32), BAR, BOUNDS, side)

    caret = panel.outline().boundingRect()
    if side == "up":
        assert panel.geometry().bottom() < BAR.top()
        assert caret.bottom() > panel.height() - 8
    else:
        assert panel.y() > BAR.bottom()
        assert caret.top() < 1


def test_the_side_it_opens_on_does_not_change_its_rows(panel):
    panel.place(QRect(200, 304, 32, 32), BAR, BOUNDS, "up")
    up = panel.height()

    panel.place(QRect(200, 304, 32, 32), BAR, BOUNDS, "down")

    assert panel.height() == up
    assert panel.size_row.geometry().height() == panel.size_row.sizeHint().height()


def test_its_colours_are_the_palette_it_was_given(panel):
    assert list(panel.colour_rows.swatches)[:2] == ["#ff0000", "#00ff00"]
    assert panel.colour_rows.swatches["#ff0000"].is_selected


def test_a_shape_without_shapes_to_pick_shows_only_its_styles(panel):
    row = panel.shape_row

    assert not any(button.isVisibleTo(panel) for button in row.shapes.values())
    assert not any(button.isVisibleTo(panel) for button in row.heads.values())
    assert all(button.isVisibleTo(panel) for button in row.dashes.values())
