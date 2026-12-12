"""The shared pieces of the redesigned overlay chrome."""

import pytest
from PySide6.QtCore import QPoint, QRectF, QSize, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtCore import QEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from snipux.rail import Menu, MenuHost, RailButton, Surface, motion, rail_position, tooltip
from snipux.rail.icons import PATHS
from tests.overlay_support import _styled_overlay


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def host():
    widget = QWidget()
    widget.resize(600, 400)
    widget.show()
    yield widget
    widget.close()


def _bar(host, top=300):
    bar = Surface(host)
    first = bar.add(RailButton("rect", "Rectangle", "R", menu=True))
    second = bar.add(RailButton("blur", "Blur", "B", menu=True))
    bar.adjustSize()
    bar.move(100, top)
    bar.show()
    return bar, first, second


def _menu():
    menu = Menu()
    menu.add_row("Copy", icon="copy", key="Enter", checked=True)
    return menu


class TestOneMenuAtATime:
    def test_opening_a_second_closes_the_first(self, host):
        _bar_, first, second = _bar(host)
        menus, one, two = MenuHost(host), _menu(), _menu()
        menus.open(one, first)
        menus.open(two, second)
        assert one.isHidden() and not two.isHidden()
        assert not first.is_open and second.is_open

    def test_toggle_closes_what_it_opened(self, host):
        _bar_, first, _second = _bar(host)
        menus, menu = MenuHost(host), _menu()
        menus.toggle(menu, first)
        menus.toggle(menu, first)
        assert menu.isHidden() and not first.is_open
        assert not menus.close()

    def test_a_menu_hidden_by_someone_else_is_not_open(self, host):
        _bar_, first, _second = _bar(host)
        menus, menu = MenuHost(host), _menu()
        menus.open(menu, first)
        menu.hide()
        assert not menus.is_open and not first.is_open

    def test_it_opens_above_its_button(self, host):
        bar, first, _second = _bar(host)
        menus, menu = MenuHost(host), _menu()
        menus.open(menu, first)
        assert menu.geometry().bottom() < bar.y() + first.y()

    def test_with_no_room_above_it_opens_below(self, host):
        bar, first, _second = _bar(host, top=4)
        menus, menu = MenuHost(host), _menu()
        menus.open(menu, first)
        assert menu.y() > bar.y() + first.height()


class TestTooltip:
    def test_it_waits_before_showing(self, host):
        _bar_, first, _second = _bar(host)
        tooltip.schedule(first)
        assert getattr(first, "_tip", None) is None
        QTest.qWait(400)
        assert first._tip.isVisible()
        assert (first._tip.text, first._tip.key) == ("Rectangle", "R")

    def test_leaving_first_means_no_tip(self, host):
        _bar_, first, _second = _bar(host)
        tooltip.schedule(first)
        tooltip.hide(first)
        QTest.qWait(400)
        assert getattr(first, "_tip", None) is None


class TestPlacement:
    BOUNDS = QRectF(0, 0, 1000, 800)
    SIZE = QSize(400, 42)

    def test_below_where_there_is_room(self):
        position, side = rail_position(QRectF(300, 200, 400, 300), self.BOUNDS, self.SIZE)
        assert (position, side) == (QPoint(300, 516), "below")

    def test_above_where_there_is_none_below(self):
        position, side = rail_position(QRectF(300, 400, 400, 390), self.BOUNDS, self.SIZE)
        assert (position.y(), side) == (342, "above")

    def test_inside_where_there_is_neither(self):
        position, side = rail_position(QRectF(0, 0, 1000, 800), self.BOUNDS, self.SIZE)
        assert (position.y(), side) == (742, "inside")


class TestMotion:
    def test_vanish_hides_at_once_and_clears_up_after_itself(self, host):
        bar, _first, _second = _bar(host)
        motion.ENABLED = True
        motion.vanish(bar, motion.RISE)
        assert bar.isHidden()
        QTest.qWait(400)
        assert len(host.findChildren(motion._Ghost)) == 0

    def test_appear_leaves_no_effect_behind(self, host):
        bar, _first, _second = _bar(host)
        motion.ENABLED = True
        motion.appear(bar, motion.RISE)
        host.grab()
        QTest.qWait(400)
        assert bar.graphicsEffect() is None


def test_every_glyph_paints(host):
    for name in PATHS:
        button = RailButton(name, parent=host)
        assert not button.grab().isNull()


def test_escape_closes_the_open_menu_and_nothing_else(qapp):
    overlay = _styled_overlay()
    button = RailButton("rect", menu=True, parent=overlay)
    button.show()
    menu = _menu()
    overlay.popups.open(menu, button)
    overlay.keyPressEvent(
        QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    )
    assert menu.isHidden()
    assert overlay.isVisible() and overlay.selection.rect is not None
    overlay.close()


class TestASplitButtonsChevron:
    def _split(self, host, top):
        bar = Surface(host)
        button = bar.add(RailButton("copy", "Copy", chevron="right"))
        bar.adjustSize()
        bar.move(100, top)
        bar.show()
        return button

    @pytest.mark.parametrize("top,side", [(300, "up"), (4, "down")])
    def test_it_points_toward_where_its_menu_actually_opened(self, host, top, side):
        button = self._split(host, top)

        MenuHost(host).open(_menu(), button, side="up")

        assert button.is_open
        assert button._menu_side == side

    def test_it_points_right_when_closed(self, host):
        button = self._split(host, 300)
        closed = button.grab().toImage()
        menus = MenuHost(host)

        menus.open(_menu(), button)
        menus.close(animate=False)

        assert button.grab().toImage() == closed

    def test_open_it_is_drawn_turned(self, host):
        button = self._split(host, 300)
        closed = button.grab().toImage()

        button.set_open(True, "down")

        assert button.grab().toImage() != closed


class TestTheGlidingHighlight:
    def test_it_ends_on_its_target(self, host):
        from snipux.rail.pill import Pill

        pill = Pill(host, 6)
        pill.move_to(QRectF(0, 0, 30, 30))
        pill.move_to(QRectF(100, 0, 30, 30))

        assert pill.current() == QRectF(100, 0, 30, 30)

    def test_on_the_way_it_is_between_the_two(self, host, monkeypatch):
        from snipux.rail.pill import Pill

        monkeypatch.setattr(motion, "ENABLED", True)
        pill = Pill(host, 6)
        pill.move_to(QRectF(0, 0, 30, 30))
        pill.move_to(QRectF(100, 0, 30, 30))
        pill._step(0.5)

        assert 0 < pill.current().x() < 100
        assert pill.target == QRectF(100, 0, 30, 30)

    def test_the_overlays_rail_lights_the_tool_in_hand(self):
        overlay = _styled_overlay()
        rail = overlay.bar

        rail.select_tool("text")

        button = rail.button_for_tool("text")
        assert rail._pill.target == QRectF(button.geometry())
