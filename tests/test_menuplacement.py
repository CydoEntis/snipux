"""Where a bar's menu opens, in rectangles alone."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize

from snipux.design import tokens
from snipux.flowbars.menuplacement import menu_top_left

OFFSET = tokens.FlowMetric.MENU_OFFSET
SIZE = QSize(100, 60)
SCREEN = QRect(-500, 0, 1000, 800)


def test_below_the_anchor_and_centred_on_it():
    anchor = QRect(0, 100, 40, 30)

    at = menu_top_left(SIZE, anchor, above=False, within=SCREEN)

    assert at == QPoint(round(anchor.center().x() - 50), anchor.bottom() + OFFSET)


def test_with_no_room_below_it_flips_above():
    anchor = QRect(0, 760, 40, 30)

    at = menu_top_left(SIZE, anchor, above=False, within=SCREEN)

    assert at.y() == anchor.top() - OFFSET - SIZE.height()


def test_with_no_room_above_it_flips_below():
    anchor = QRect(0, 10, 40, 30)

    at = menu_top_left(SIZE, anchor, above=True, within=SCREEN)

    assert at.y() == anchor.bottom() + OFFSET


def test_it_stays_on_a_screen_left_of_the_primary():
    at = menu_top_left(SIZE, QRect(-500, 100, 20, 20), above=False, within=SCREEN)

    assert at.x() == SCREEN.left()


def test_no_screen_to_ask_leaves_it_where_it_falls():
    at = menu_top_left(SIZE, QRect(-5000, 10, 20, 20), above=True, within=None)

    assert at.y() == 10 - OFFSET - SIZE.height()
