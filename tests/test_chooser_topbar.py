"""The top bar: the switch, the dropdown's button and Close, and where it
goes."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QRectF

from tests.chooser_support import click, hosted_chooser
# Fixtures: pytest finds them by name in the module that uses them.
from tests.chooser_support import _no_windows_left_behind, qapp  # noqa: F401


class TestTheBar:
    def test_the_button_names_the_mode(self):
        _host, chooser = hosted_chooser()

        chooser.set_mode("Window", announce=False)

        assert chooser.row.area.label == "Window"
        assert chooser.row.area.icon_name == "window"

    def test_close_cancels_the_snip(self):
        _host, chooser = hosted_chooser()
        chooser.set_screen(QRectF(0, 0, 900, 700), QPoint(0, 0))
        cancelled = []
        chooser.cancelled.connect(lambda: cancelled.append(True))

        click(chooser.row.close_button)

        assert cancelled == [True]

    @pytest.mark.parametrize("kind,position", [("stills", 0.0), ("record", 1.0)])
    def test_the_highlight_sits_under_the_chosen_side(self, kind, position):
        _host, chooser = hosted_chooser()

        chooser.set_kind(kind)

        assert chooser.row.kind_switch.position == position

    def test_record_is_red_only_when_chosen(self):
        _host, chooser = hosted_chooser()
        assert chooser.row.record.icon_colour is None

        chooser.set_kind("record")

        assert chooser.row.record.icon_colour is not None


class TestWhereItGoes:
    def test_it_is_centred_16px_under_the_monitors_top(self):
        _host, chooser = hosted_chooser((1920, 1080))

        chooser.set_screen(QRectF(0, 0, 1920, 1080), QPoint(0, 0))

        bar = chooser.row.geometry()
        assert bar.top() == 16
        assert abs(bar.center().x() - 960) <= 1

    def test_on_a_monitor_with_a_negative_origin(self):
        _host, chooser = hosted_chooser((3200, 1080))

        chooser.set_screen(QRectF(-1280, 0, 1280, 1024), QPoint(-1280, 0))

        assert abs(chooser.row.geometry().center().x() - 640) <= 1

    def test_it_stays_centred_as_it_changes_width(self):
        _host, chooser = hosted_chooser((1920, 1080))
        chooser.set_screen(QRectF(0, 0, 1920, 1080), QPoint(0, 0))

        chooser.set_mode("Full screen", announce=False)

        assert abs(chooser.row.geometry().center().x() - 960) <= 1

    def test_it_folds_to_a_tab_and_space_opens_its_menu(self):
        _host, chooser = hosted_chooser()
        chooser.set_screen(QRectF(0, 0, 900, 700), QPoint(0, 0))

        chooser.collapse()
        assert chooser.row.isHidden()
        assert not chooser.tab.isHidden()

        assert chooser.handle_key(0x20, " ")
        assert chooser.menu is not None

    @pytest.mark.parametrize(
        "selection, rail, at_top",
        [
            # In the middle: the top.
            (QRectF(200, 200, 400, 300), QRectF(200, 516, 500, 42), True),
            # Up against the top edge: the bottom.
            (QRectF(200, 0, 500, 300), QRectF(200, 316, 500, 42), False),
            # Its rail up there instead: the bottom too.
            (QRectF(200, 80, 500, 600), QRectF(200, 20, 500, 42), False),
            # The whole screen: over the picture, but never over the rail.
            (QRectF(0, 0, 900, 700), QRectF(200, 642, 500, 42), True),
            (QRectF(0, 0, 900, 700), QRectF(200, 16, 500, 42), False),
        ],
    )
    def test_it_keeps_clear_of_the_selection_and_its_rail(self, selection, rail, at_top):
        _host, chooser = hosted_chooser()

        chooser.set_screen(QRectF(0, 0, 900, 700), QPoint(0, 0), selection, rail)

        bar = QRectF(chooser.row.geometry())
        assert (bar.top() == 16) == at_top
        assert not bar.intersects(rail)
