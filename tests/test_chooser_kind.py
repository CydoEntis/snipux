"""The chooser's stills and record sides, and what a flip carries over.

UI and state only -- nothing here calls into `recording.py` or a platform.
What needs a hosting `OverlayWindow` -- presses kept off the frame, placement
against real monitors, the collapse once a selection exists -- is in
test_overlay.py. The test_chooser_*.py files build `Chooser(parent=None)`
directly.
"""

from __future__ import annotations

import pytest

from snipux.chooser import Chooser
from snipux.chooser.destinations import AFTER_ROWS, RECORD_AFTER_ROWS
from snipux.design import tokens
from tests.chooser_support import click
# Fixtures: pytest finds them by name in the module that uses them.
from tests.chooser_support import _no_windows_left_behind, qapp  # noqa: F401


class TestTheKindDefaultsToStills:
    def test_a_fresh_chooser_starts_on_stills(self):
        chooser = Chooser(parent=None)

        assert chooser.kind == "stills"
        assert chooser.row.stills.is_active()
        assert not chooser.row.record.is_active()


class TestPickingTheKind:
    """Camera and record are a pair of buttons in one well. A click on either
    picks that side, rather than flipping whichever side is current."""

    def test_the_record_side_opens_on_the_configured_destination(self):
        # Recording's destination is a Settings row now. The chooser used
        # to reset to tokens.RECORD_AFTER_DEFAULT on every switch to the
        # record side, so a stored preference had nowhere to take effect.
        chooser = Chooser(parent=None)
        chooser.set_record_after_default("save")

        chooser.set_kind("record")

        assert chooser.after == "save"

    def test_the_record_default_applies_immediately_when_already_recording(self):
        chooser = Chooser(parent=None)
        chooser.set_kind("record")

        chooser.set_record_after_default("save")

        assert chooser.after == "save"

    def test_a_stills_only_destination_is_refused_as_a_record_default(self):
        # "review" is a stills id; nothing downstream of a recording knows
        # what to do with it, so it must not become the record side's seed.
        chooser = Chooser(parent=None)

        chooser.set_record_after_default("review")
        chooser.set_kind("record")

        assert chooser.after == tokens.RECORD_AFTER_DEFAULT

    def test_clicking_record_picks_record(self):
        chooser = Chooser(parent=None)

        click(chooser.row.record)

        assert chooser.kind == "record"
        assert chooser.row.record.is_active()
        assert not chooser.row.stills.is_active()

    def test_clicking_stills_picks_stills(self):
        chooser = Chooser(parent=None)
        chooser.set_kind("record")

        click(chooser.row.stills)

        assert chooser.kind == "stills"

    def test_clicking_the_side_already_picked_changes_nothing(self):
        chooser = Chooser(parent=None)
        emitted = []
        chooser.kindChanged.connect(emitted.append)

        click(chooser.row.stills)

        assert chooser.kind == "stills"
        assert emitted == []

    def test_it_changes_only_kind_when_the_current_selection_still_fits(self):
        # Region is valid on both sides, so picking record with it already
        # chosen must not touch phase or mode, and must not announce a mode.
        chooser = Chooser(parent=None)
        mode_chosen = []
        fired = []
        chooser.modeChosen.connect(mode_chosen.append)
        chooser.fireImmediately.connect(fired.append)

        click(chooser.row.record)

        assert chooser.kind == "record"
        assert chooser.phase == "choosing"
        assert chooser.mode == "Region"
        assert chooser.after == "instant"
        assert mode_chosen == []
        assert fired == []


class TestKindPersistsAcrossReopen:
    def test_reopen_leaves_kind_alone(self):
        chooser = Chooser(parent=None)
        chooser.set_kind("record")
        chooser.collapse()

        chooser.reopen()

        assert chooser.kind == "record"
        assert chooser.phase == "choosing"


class TestKindChangedSignal:
    """`kindChanged` is how the row tells the window outside it which side
    is showing -- the stills bar and the recording pill are not the same
    furniture. The side itself is never persisted (bars/divergences.md 25),
    so every real flip still has to be announced.
    """

    def test_flipping_the_kind_emits_the_new_kind(self):
        chooser = Chooser(parent=None)
        emitted = []
        chooser.kindChanged.connect(emitted.append)

        chooser.set_kind("record")

        assert emitted == ["record"]

    def test_setting_the_same_kind_again_emits_nothing(self):
        chooser = Chooser(parent=None)
        emitted = []
        chooser.kindChanged.connect(emitted.append)

        chooser.set_kind("stills")

        assert emitted == []

    def test_an_invalid_kind_emits_nothing(self):
        chooser = Chooser(parent=None)
        emitted = []
        chooser.kindChanged.connect(emitted.append)

        chooser.set_kind("nonsense")

        assert emitted == []


class TestDelayChangedSignal:
    """#73: the row's delay has to reach the capture, and `delayChanged` is
    the only way out of this widget -- nothing downstream reads `delay`.
    """

    def test_picking_a_delay_emits_it(self):
        chooser = Chooser(parent=None)
        emitted = []
        chooser.delayChanged.connect(emitted.append)

        chooser.set_delay("5s")

        assert emitted == ["5s"]

    def test_the_same_delay_again_emits_nothing(self):
        # The overlay seeds this back from the bar's popover; a signal here
        # would send the value straight back to where it came from.
        chooser = Chooser(parent=None)
        chooser.set_delay("5s")
        emitted = []
        chooser.delayChanged.connect(emitted.append)

        chooser.set_delay("5s")

        assert emitted == []

    def test_a_delay_that_is_not_offered_is_refused(self):
        chooser = Chooser(parent=None)
        emitted = []
        chooser.delayChanged.connect(emitted.append)

        chooser.set_delay("7s")

        assert chooser.delay == tokens.DELAY_DEFAULT
        assert emitted == []

    def test_clicking_the_flag_cycles_every_delay_and_back_to_none(self):
        chooser = Chooser(parent=None)
        emitted = []
        chooser.delayChanged.connect(emitted.append)

        for _ in tokens.DELAYS:
            click(chooser.row.delay_flag)

        assert emitted == tokens.DELAYS[1:] + [tokens.DELAYS[0]]


class TestSwitchingToRecordSnapsAnUnavailableMode:
    # Browser stays off the record side: nothing has driven it end to end.
    @pytest.mark.parametrize("mode", ["Browser"])
    def test_it_snaps_to_region(self, mode):
        chooser = Chooser(parent=None)
        chooser.set_browser_available(True)
        chooser.set_mode(mode, announce=False)
        assert chooser.mode == mode

        chooser.set_kind("record")

        assert chooser.mode == "Region"

    def test_a_mode_already_valid_on_the_record_side_is_left_alone(self):
        chooser = Chooser(parent=None)
        chooser.set_mode("Full screen", announce=False)

        chooser.set_kind("record")

        assert chooser.mode == "Full screen"

    def test_switching_back_to_stills_needs_no_snap(self):
        chooser = Chooser(parent=None)
        chooser.set_browser_available(True)
        chooser.set_mode("Browser", announce=False)
        chooser.set_kind("record")
        assert chooser.mode == "Region"

        chooser.set_kind("stills")

        assert chooser.mode == "Region"


class TestSwitchingToRecordSnapsAnUnavailableAfter:
    @pytest.mark.parametrize("after", ["edit", "review"])
    def test_it_snaps_to_instant(self, after):
        chooser = Chooser(parent=None)
        chooser.set_after(after)

        chooser.set_kind("record")

        assert chooser.after == "instant"

    def test_an_after_already_valid_on_the_record_side_is_left_alone(self):
        chooser = Chooser(parent=None)
        chooser.set_after("instant")

        chooser.set_kind("record")

        assert chooser.after == "instant"


class TestFlippingKindDoesNotLeakTheDestination:
    """The two vocabularies overlap on `instant` and `save`, so a stills
    destination displaced by the record side used to stay displaced on the
    way back -- and `instant` takes the shot the moment the drag ends, with
    no overlay and no toolbar.
    """

    def test_the_stills_destination_comes_back(self):
        chooser = Chooser(parent=None)
        chooser.set_after("edit")

        chooser.set_kind("record")
        chooser.set_kind("stills")

        assert chooser.after == "edit"

    def test_it_survives_several_round_trips(self):
        chooser = Chooser(parent=None)
        chooser.set_after("review")

        for _ in range(3):
            chooser.set_kind("record")
            chooser.set_kind("stills")

        assert chooser.after == "review"

    def test_the_record_side_still_gets_its_own_default(self):
        chooser = Chooser(parent=None)
        chooser.set_after("edit")

        chooser.set_kind("record")

        assert chooser.after == tokens.RECORD_AFTER_DEFAULT

    def test_a_destination_chosen_on_the_record_side_is_kept_there(self):
        chooser = Chooser(parent=None)
        chooser.set_after("edit")
        chooser.set_kind("record")
        chooser.set_after("save")

        chooser.set_kind("stills")
        chooser.set_kind("record")

        assert chooser.after == "save"

    def test_a_shared_id_is_not_treated_as_displaced(self):
        chooser = Chooser(parent=None)
        chooser.set_after("save")

        chooser.set_kind("record")
        chooser.set_kind("stills")

        assert chooser.after == "save"


class TestTheDestinationVocabularies:
    def test_stills_offers_instant_edit_save_and_review(self):
        assert [value for value, *_rest in AFTER_ROWS] == ["instant", "edit", "save", "review"]

    def test_record_offers_copy_save_open_and_gif(self):
        assert [value for value, *_rest in RECORD_AFTER_ROWS] == [
            "instant", "save", "open", "gif",
        ]

    def test_the_two_lists_agree_on_what_the_shared_ids_mean(self):
        stills = {value for value, *_rest in AFTER_ROWS}
        record = {value for value, *_rest in RECORD_AFTER_ROWS}

        assert stills & record == {"instant", "save"}

    def test_stills_ids_still_round_trip_through_storage(self):
        # `load_after_capture` validates against `tokens.AFTER_CAPTURE`, so
        # a destination the row offers but storage rejects would fall back to
        # the default the moment it was read back.
        from snipux import setup_desktop

        for identifier, *_rest in AFTER_ROWS:
            setup_desktop.save_after_capture(identifier)
            assert setup_desktop.load_after_capture() == identifier

    def test_the_notes_cover_exactly_the_stills_destinations(self):
        # Two surfaces, two lengths of prose, one list of destinations.
        assert set(tokens.CHOOSER_AFTER_NOTE) == {
            value for value, _label, _description in tokens.AFTER_CAPTURE
        }

    def test_the_notes_cover_exactly_the_record_destinations(self):
        assert set(tokens.CHOOSER_RECORD_AFTER_NOTE) == {
            value for value, _label, _description in tokens.RECORDING_AFTER
        }
