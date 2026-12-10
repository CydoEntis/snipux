"""The capture dropdown: its modes, and what a screenshot has under them."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QSizeF, Qt

from snipux.design import tokens
from tests.chooser_support import click, every_mode_available, hosted_chooser, open_menu
# Fixtures: pytest finds them by name in the module that uses them.
from tests.chooser_support import _no_windows_left_behind, qapp  # noqa: F401

ORDER = [
    "Region", "Window", "Full screen", "Last region",
    "Active window", "Browser", "Scroll",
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

    def test_each_shows_its_key(self):
        _host, chooser = hosted_chooser()
        every_mode_available(chooser)

        rows = open_menu(chooser).rows

        assert [rows[mode].key for mode in ("Region", "Window", "Full screen")] == [
            "Drag", "Click", "F",
        ]
        assert rows["Last region"].key.endswith("L")
        assert rows["Scroll"].key == "Shift S"

    def test_last_region_shows_the_size_it_restores(self):
        _host, chooser = hosted_chooser()
        chooser.set_last_region(QSizeF(640, 480))

        assert "640 × 480" in open_menu(chooser).rows["Last region"].key

    @pytest.mark.parametrize(
        "mode,reason",
        [
            ("Last region", tokens.LAST_REGION_NONE),
            ("Active window", tokens.ACTIVE_WINDOW_UNAVAILABLE),
            ("Browser", tokens.BROWSER_UNAVAILABLE),
        ],
    )
    def test_one_that_cannot_be_picked_is_greyed_with_why(self, mode, reason):
        _host, chooser = hosted_chooser()

        row = open_menu(chooser).rows[mode]

        assert not row.isEnabled()
        assert row.key == reason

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
    def test_a_recording_has_modes_only(self):
        _host, chooser = hosted_chooser()
        chooser.set_kind("record")

        menu = open_menu(chooser)

        assert menu.delay_row is None
        assert menu.after_row is None
        assert menu.hide_row is None

    def test_picking_a_delay_sets_it_and_leaves_the_menu_open(self):
        _host, chooser = hosted_chooser()
        emitted = []
        chooser.delayChanged.connect(emitted.append)
        menu = open_menu(chooser)

        click(menu.delay_row.buttons["5s"])

        assert emitted == ["5s"]
        assert chooser.menu is menu
        assert menu.delay_row.buttons["5s"].is_on
        assert "5s" in chooser.row.area.label

    @pytest.mark.parametrize("after", ["instant", "review", "edit"])
    def test_picking_what_follows_the_selection(self, after):
        _host, chooser = hosted_chooser()
        chooser.set_after("save")
        emitted = []
        chooser.afterChanged.connect(emitted.append)

        click(open_menu(chooser).after_row.buttons[after])

        assert emitted == [after]

    def test_save_shows_as_annotating(self):
        _host, chooser = hosted_chooser()
        chooser.set_after("save")

        assert open_menu(chooser).after_row.buttons["edit"].is_on

    def test_hide_sensitive_toggles_and_says_so(self):
        _host, chooser = hosted_chooser()
        emitted = []
        chooser.hideSensitiveChanged.connect(emitted.append)

        menu = open_menu(chooser)
        click(menu.hide_row)
        click(menu.hide_row)

        assert emitted == [True, False]
        assert chooser.hide_sensitive is False

    def test_seeding_hide_sensitive_never_reports(self):
        _host, chooser = hosted_chooser()
        emitted = []
        chooser.hideSensitiveChanged.connect(emitted.append)

        chooser.set_hide_sensitive(True)

        assert emitted == []
        assert open_menu(chooser).hide_row.is_checked

    def test_hide_sensitive_is_greyed_where_text_cannot_be_read(self):
        _host, chooser = hosted_chooser()
        chooser.set_hide_sensitive_available(False, "No text reader here")

        menu = open_menu(chooser)

        assert not chooser.hide_sensitive_available
        assert not menu.hide_row.isEnabled()
