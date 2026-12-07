"""The chooser's modes: which can be picked, and what a pick does."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QSizeF, Qt

from snipux.chooser import Chooser
from snipux.design import tokens
from tests.chooser_support import click, every_mode_available
# Fixtures: pytest finds them by name in the module that uses them.
from tests.chooser_support import _no_windows_left_behind, qapp  # noqa: F401


class TestFullScreenBehavesDifferentlyPerKind:
    def test_stills_still_fires_immediately(self):
        chooser = Chooser(parent=None)
        fired = []
        chooser.fireImmediately.connect(fired.append)

        chooser.set_mode("Full screen")

        assert fired == [tokens.MONITOR_MODES[0]]
        assert chooser.phase == "choosing"

    def test_record_announces_it_as_chosen_instead(self):
        # Nothing is filmed from a pick: the record side arms the ready
        # stage, where Record is pressed.
        chooser = Chooser(parent=None)
        chooser.set_kind("record")
        fired, chosen = [], []
        chooser.fireImmediately.connect(fired.append)
        chooser.modeChosen.connect(chosen.append)

        chooser.set_mode("Full screen")

        assert fired == []
        assert chosen == ["Full screen"]
        assert chooser.phase == "choosing"


class TestFullScreenArmsWithMoreThanOneMonitor:
    """#53: which monitor is still a choice when there is more than one, so
    Full screen does not capture on the pick there
    (docs/design/bars/divergences.md 3).
    """

    def test_it_is_announced_as_chosen_on_a_desk_with_more_than_one(self):
        chooser = Chooser(parent=None)
        chooser.set_monitor_count(3)
        fired, chosen = [], []
        chooser.fireImmediately.connect(fired.append)
        chooser.modeChosen.connect(chosen.append)

        chooser.set_mode("Full screen")

        assert fired == []
        assert chosen == ["Full screen"]
        assert chooser.phase == "choosing"

    def test_one_monitor_still_fires_on_the_pick(self):
        chooser = Chooser(parent=None)
        chooser.set_monitor_count(1)
        fired = []
        chooser.fireImmediately.connect(fired.append)

        chooser.set_mode("Full screen")

        assert fired == ["Full screen"]

    @pytest.mark.parametrize("mode", [tokens.BROWSER_MODE, tokens.ACTIVE_WINDOW_MODE])
    def test_modes_aimed_at_something_else_fire_however_many_monitors(self, mode):
        # A page or a window is one rectangle wherever it is; there is no
        # monitor to choose.
        chooser = Chooser(parent=None)
        every_mode_available(chooser)
        chooser.set_monitor_count(3)
        fired = []
        chooser.fireImmediately.connect(fired.append)

        chooser.set_mode(mode)

        assert fired == [mode]

    def test_the_hint_says_to_click_a_monitor(self):
        # "Grabs this monitor the moment you choose it" would be untrue.
        chooser = Chooser(parent=None)
        chooser.set_monitor_count(2)

        chooser.set_mode("Full screen", announce=False)

        assert chooser.hint.text == tokens.MULTI_MONITOR_NEXT_STEP["Full screen"]

    def test_with_one_monitor_the_hint_is_unchanged(self):
        chooser = Chooser(parent=None)

        chooser.set_mode("Full screen", announce=False)

        assert chooser.hint.text == tokens.MODE_NEXT_STEP["Full screen"]


class TestPickingAModeDoesNotArmIt:
    """#66: the row stays up until the user drags or clicks a window. A pick
    only says what the next drag or click takes; the overlay folds the row
    to its tab once a selection exists, and nothing in here can.
    """

    @pytest.mark.parametrize("mode", ["Region", "Window"])
    def test_the_row_stays_open(self, mode):
        chooser = Chooser(parent=None)
        chosen = []
        chooser.modeChosen.connect(chosen.append)

        chooser.set_mode(mode)

        assert chosen == [mode]
        assert chooser.phase == "choosing"

    def test_collapse_and_reopen_are_the_only_ways_between_row_and_tab(self):
        chooser = Chooser(parent=None)

        chooser.collapse()
        chooser.set_mode("Window")
        assert chooser.phase == "collapsed"

        chooser.reopen()
        assert chooser.phase == "choosing"

    def test_collapsing_closes_an_open_menu(self):
        chooser = Chooser(parent=None)
        click(chooser.row.mode_chip)
        assert chooser._menu is not None

        chooser.collapse()

        assert chooser._menu is None
        assert not chooser.row.mode_chip.is_open()


class TestRecordSideModeSelectionIsInert:
    @pytest.mark.parametrize("mode", ["Browser"])
    def test_picking_a_disabled_mode_leaves_it_unchanged(self, mode):
        chooser = Chooser(parent=None)
        chooser.set_kind("record")

        chooser.set_mode(mode)

        assert chooser.mode == "Region"
        assert chooser.phase == "choosing"

    @pytest.mark.parametrize("key,mode", [("B", "Browser")])
    def test_the_shortcut_key_is_inert_too(self, key, mode):
        chooser = Chooser(parent=None)
        chooser.set_kind("record")

        chooser.handle_key(ord(key), key)

        assert chooser.mode == "Region"

    def test_window_is_live_on_the_record_side(self):
        # It resolves to a rect exactly like a dragged region does, which is
        # all the recorder ever wanted.
        chooser = Chooser(parent=None)
        chooser.set_kind("record")

        chooser.set_mode("Window")

        assert chooser.mode == "Window"


class TestLastRegionIsAMode:
    """#66: Last region answers "what to capture", so it is a mode -- a row
    under the rule, subtitled with the dimensions it restores -- rather than
    a toggle beside the mode."""

    def test_it_is_greyed_until_something_was_captured(self):
        chooser = Chooser(parent=None)

        _rows, spec = chooser._mode_rows()

        assert (spec.disabled, spec.subtitle) == (True, tokens.LAST_REGION_NONE)

    def test_its_subtitle_is_the_dimensions_it_restores_in_mono(self):
        chooser = Chooser(parent=None)

        chooser.set_last_region(QSizeF(1017, 562))

        _rows, spec = chooser._mode_rows()
        assert (spec.disabled, spec.subtitle, spec.subtitle_mono) == (
            False, "1017 × 562", True
        )
        assert (spec.label, spec.glyph, spec.shortcut) == (
            tokens.LAST_REGION_MODE, tokens.LAST_REGION_GLYPH, tokens.LAST_REGION_SHORTCUT
        )

    def test_a_region_off_these_monitors_says_so(self):
        chooser = Chooser(parent=None)

        chooser.set_last_region(None, tokens.LAST_REGION_OFF_DESK)

        _rows, spec = chooser._mode_rows()
        assert (spec.disabled, spec.subtitle) == (True, tokens.LAST_REGION_OFF_DESK)

    def test_greyed_it_cannot_be_chosen(self):
        chooser = Chooser(parent=None)

        chooser.set_mode(tokens.LAST_REGION_MODE)
        chooser.handle_key(Qt.Key.Key_R, "R", Qt.KeyboardModifier.ShiftModifier)

        assert chooser.mode == "Region"

    def test_choosing_it_restores_at_once_on_the_stills_side(self):
        chooser = Chooser(parent=None)
        chooser.set_last_region(QSizeF(640, 480))
        fired = []
        chooser.fireImmediately.connect(fired.append)

        chooser.set_mode(tokens.LAST_REGION_MODE)

        assert fired == [tokens.LAST_REGION_MODE]
        assert chooser.phase == "choosing"

    def test_on_the_record_side_it_is_announced_as_chosen(self):
        chooser = Chooser(parent=None)
        chooser.set_last_region(QSizeF(640, 480))
        chooser.set_kind("record")
        fired, chosen = [], []
        chooser.fireImmediately.connect(fired.append)
        chooser.modeChosen.connect(chosen.append)

        chooser.set_mode(tokens.LAST_REGION_MODE)

        assert (fired, chosen) == ([], [tokens.LAST_REGION_MODE])

    def test_shift_r_chooses_it(self):
        chooser = Chooser(parent=None)
        chooser.set_last_region(QSizeF(640, 480))

        handled = chooser.handle_key(Qt.Key.Key_R, "R", Qt.KeyboardModifier.ShiftModifier)

        assert handled
        assert chooser.mode == tokens.LAST_REGION_MODE

    def test_plain_r_is_still_region(self):
        chooser = Chooser(parent=None)
        chooser.set_last_region(QSizeF(640, 480))
        chooser.set_mode("Window", announce=False)

        chooser.handle_key(Qt.Key.Key_R, "r")

        assert chooser.mode == "Region"

    def test_picking_it_and_picking_away_are_what_the_next_snip_opens_on(self):
        chooser = Chooser(parent=None)
        chooser.set_last_region(QSizeF(640, 480))
        emitted = []
        chooser.reuseLastRegionChanged.connect(emitted.append)

        chooser.set_mode(tokens.LAST_REGION_MODE)
        chooser.set_mode(tokens.LAST_REGION_MODE)
        chooser.set_mode("Window")
        chooser.set_mode("Region")

        assert emitted == [True, False]

    def test_seeding_it_opens_on_it_without_a_signal(self):
        chooser = Chooser(parent=None)
        chooser.set_last_region(QSizeF(640, 480))
        emitted = []
        for signal in (chooser.reuseLastRegionChanged, chooser.modeChosen, chooser.fireImmediately):
            signal.connect(emitted.append)

        chooser.set_reuse_last_region(True)

        assert chooser.mode == tokens.LAST_REGION_MODE
        assert chooser.reuse_last_region is True
        assert emitted == []

    def test_seeding_it_with_nothing_to_restore_leaves_region(self):
        chooser = Chooser(parent=None)

        chooser.set_reuse_last_region(True)

        assert chooser.mode == "Region"

    def test_seeding_it_on_the_record_side_leaves_region(self):
        # Opening a recording on a rectangle would arm the recording.
        chooser = Chooser(parent=None)
        chooser.set_last_region(QSizeF(640, 480))
        chooser.set_kind("record")

        chooser.set_reuse_last_region(True)

        assert chooser.mode == "Region"

    def test_losing_what_it_restores_falls_back_to_region(self):
        chooser = Chooser(parent=None)
        chooser.set_last_region(QSizeF(640, 480))
        chooser.set_mode(tokens.LAST_REGION_MODE, announce=False)

        chooser.set_last_region(None, tokens.LAST_REGION_OFF_DESK)

        assert chooser.mode == "Region"

    def test_its_hint_is_its_own(self):
        chooser = Chooser(parent=None)
        chooser.set_last_region(QSizeF(640, 480))

        chooser.set_mode(tokens.LAST_REGION_MODE, announce=False)

        assert (chooser.hint.glyph, chooser.hint.text) == (
            tokens.LAST_REGION_GLYPH, tokens.MODE_NEXT_STEP[tokens.LAST_REGION_MODE]
        )


class TestActiveWindowNeedsAWindowToTake:
    def test_the_shortcut_is_inert_while_the_row_is_disabled(self):
        chooser = Chooser(parent=None)

        chooser.handle_key(ord("A"), "A")

        assert chooser.mode == "Region"

    def test_with_a_window_found_choosing_it_fires(self):
        chooser = Chooser(parent=None)
        chooser.set_active_window_available(True)
        fired, chosen = [], []
        chooser.fireImmediately.connect(fired.append)
        chooser.modeChosen.connect(chosen.append)

        chooser.set_mode(tokens.ACTIVE_WINDOW_MODE)

        assert (fired, chosen) == ([tokens.ACTIVE_WINDOW_MODE], [])

    def test_browser_needs_a_browser_to_be_picked(self):
        chooser = Chooser(parent=None)
        chooser.set_mode(tokens.BROWSER_MODE)
        assert chooser.mode == "Region"

        chooser.set_browser_available(True)
        chooser.set_mode(tokens.BROWSER_MODE)

        assert chooser.mode == tokens.BROWSER_MODE
