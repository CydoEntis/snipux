"""The capture dropdown: its modes, and what a screenshot has under them."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QSizeF, Qt

from snipux.design import tokens
from tests.chooser_support import click, every_mode_available, hosted_chooser, open_menu
# Fixtures: pytest finds them by name in the module that uses them.
from tests.chooser_support import _no_windows_left_behind, qapp  # noqa: F401

# Read down each column, left to right: Area, Window, Screen.
ORDER = [
    "Last region", "Region", "Freeform", "Scroll",
    "Window", "Active window", "Browser",
    "Full screen", "Webcam",
]


class TestTheModeRows:
    def test_there_is_one_per_mode_in_order(self):
        _host, chooser = hosted_chooser()

        assert list(open_menu(chooser).rows) == ORDER

    def test_the_chosen_one_is_ticked(self):
        _host, chooser = hosted_chooser()
        chooser.set_mode("Window", announce=False)

        menu = open_menu(chooser)

        assert [mode for mode, row in menu.rows.items() if row.is_checked] == ["Window"]

    def test_an_available_mode_shows_no_key_or_size_beside_it(self):
        _host, chooser = hosted_chooser()
        every_mode_available(chooser)
        chooser.set_last_region(QSizeF(640, 480))

        rows = open_menu(chooser).rows

        assert all(row.key == "" for row in rows.values())

    @pytest.mark.parametrize("mode", ["Last region", "Active window", "Browser"])
    def test_one_that_cannot_be_picked_is_only_greyed_out(self, mode):
        _host, chooser = hosted_chooser()

        row = open_menu(chooser).rows[mode]

        assert not row.isEnabled()
        assert row.key == ""

    @pytest.mark.parametrize("mode", ["Scroll", "Browser", "Webcam"])
    def test_one_that_cannot_be_recorded_says_so_under_the_mouse(self, mode):
        _host, chooser = hosted_chooser()
        every_mode_available(chooser)
        chooser.set_kind("record")

        row = open_menu(chooser).rows[mode]

        assert not row.isEnabled()
        assert row.toolTip() == tokens.RECORD_DISABLED_MODES[mode]

    def test_the_dropdown_drops_down_centred_under_the_mode_button(self):
        host, chooser = hosted_chooser()
        host.resize(1600, 900)
        host.show()
        chooser.row.move(600, 300)
        menu = open_menu(chooser)
        area = chooser.row.area
        area_centre = area.mapTo(menu.parentWidget(), area.rect().center()).x()

        assert abs(menu.geometry().center().x() - area_centre) <= 1

    def test_picking_one_adopts_it_and_closes_the_menu(self):
        _host, chooser = hosted_chooser()
        chosen = []
        chooser.modeChosen.connect(chosen.append)

        click(open_menu(chooser).rows["Window"])

        assert chosen == ["Window"]
        assert chooser.mode == "Window"
        assert chooser.menu is None
        assert chooser.row.area.label == "Window"

    def test_full_screen_captures_on_the_pick(self):
        _host, chooser = hosted_chooser()
        fired = []
        chooser.fireImmediately.connect(fired.append)

        click(open_menu(chooser).rows["Full screen"])

        assert fired == ["Full screen"]


class TestOpeningAndClosing:
    def test_a_second_click_closes_it(self):
        _host, chooser = hosted_chooser()
        open_menu(chooser)

        click(chooser.row.area)

        assert chooser.menu is None
        assert not chooser.row.area.is_open

    def test_escape_closes_it_without_cancelling_the_snip(self):
        _host, chooser = hosted_chooser()
        cancelled = []
        chooser.cancelled.connect(lambda: cancelled.append(True))
        open_menu(chooser)

        chooser.handle_key(Qt.Key.Key_Escape, "")

        assert chooser.menu is None
        assert cancelled == []

    def test_a_modes_letter_works_with_it_open(self):
        _host, chooser = hosted_chooser()
        open_menu(chooser)

        chooser.handle_key(Qt.Key.Key_W, "w")

        assert chooser.mode == "Window"
        assert chooser.menu is None

    def test_collapsing_closes_it(self):
        _host, chooser = hosted_chooser()
        open_menu(chooser)

        chooser.collapse()

        assert chooser.menu is None


class TestUnderTheRule:
    def test_a_recording_greys_hide_sensitive_with_why(self):
        _host, chooser = hosted_chooser()
        chooser.set_kind("record")

        button = chooser.row.hide_button

        assert not button.isEnabled()
        assert button.tip_text == "Screenshots only"

    def test_hide_sensitive_toggles_and_says_so(self):
        _host, chooser = hosted_chooser()
        emitted = []
        chooser.hideSensitiveChanged.connect(emitted.append)

        click(chooser.row.hide_button)
        click(chooser.row.hide_button)

        assert emitted == [True, False]
        assert chooser.hide_sensitive is False

    def test_seeding_hide_sensitive_never_reports(self):
        _host, chooser = hosted_chooser()
        emitted = []
        chooser.hideSensitiveChanged.connect(emitted.append)

        chooser.set_hide_sensitive(True)

        assert emitted == []
        assert chooser.row.hide_button.is_on

    def test_hide_sensitive_is_greyed_where_text_cannot_be_read(self):
        _host, chooser = hosted_chooser()
        chooser.set_hide_sensitive_available(False, "No text reader here")

        assert not chooser.hide_sensitive_available
        assert not chooser.row.hide_button.isEnabled()
