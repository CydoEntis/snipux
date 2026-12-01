"""The record shortcut as it is remembered, and the one key it cannot be."""

import json

import pytest

from snipux import setup_desktop


class TestRecordShortcutConfig:
    """The second remembered shortcut. Unlike the snip one it may be none
    at all, and "none" has to survive being written down.
    """

    def test_defaults_when_nothing_is_stored(self, tmp_path):
        assert setup_desktop.DEFAULT_RECORD_SHORTCUT == "Control+Alt+R"
        assert setup_desktop.load_record_shortcut(tmp_path) == "Control+Alt+R"

    def test_a_saved_shortcut_round_trips(self, tmp_path):
        assert setup_desktop.save_record_shortcut("Super+Shift+V", tmp_path)

        assert setup_desktop.load_record_shortcut(tmp_path) == "Super+Shift+V"

    @pytest.mark.parametrize("off", [None, ""])
    def test_off_round_trips_as_off(self, tmp_path, off):
        assert setup_desktop.save_record_shortcut(off, tmp_path)

        assert setup_desktop.load_record_shortcut(tmp_path) is None
        # Written, not removed: a missing key would read as the default
        # again and the shortcut would come back on its own.
        stored = json.loads(setup_desktop.config_path(tmp_path).read_text())
        assert stored["record_shortcut"] == ""

    def test_a_stored_null_is_off_too(self, tmp_path):
        path = setup_desktop.config_path(tmp_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"record_shortcut": null}')

        assert setup_desktop.load_record_shortcut(tmp_path) is None

    @pytest.mark.parametrize("word", ["off", "None", " "])
    def test_off_written_by_hand_is_off(self, tmp_path, word):
        path = setup_desktop.config_path(tmp_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"record_shortcut": word}))

        assert setup_desktop.load_record_shortcut(tmp_path) is None

    def test_a_bad_value_does_not_take_the_snip_shortcuts_key(self, tmp_path):
        setup_desktop.save_shortcut("Control+Alt+R", tmp_path)
        path = setup_desktop.config_path(tmp_path)
        path.write_text('{"shortcut": "Control+Alt+R", "record_shortcut": "R"}')

        assert setup_desktop.load_record_shortcut(tmp_path) is None

    def test_turning_it_back_on_is_not_stuck_off(self, tmp_path):
        setup_desktop.save_record_shortcut(None, tmp_path)
        setup_desktop.save_record_shortcut("Control+Alt+R", tmp_path)

        assert setup_desktop.load_record_shortcut(tmp_path) == "Control+Alt+R"

    @pytest.mark.parametrize("junk", ['"R"', "17", '"Control+Alt+R now"', "[]"])
    def test_a_value_that_is_not_a_shortcut_falls_back_to_the_default(self, tmp_path, junk):
        path = setup_desktop.config_path(tmp_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'{{"record_shortcut": {junk}}}')

        assert setup_desktop.load_record_shortcut(tmp_path) == "Control+Alt+R"

    def test_it_starts_off_when_the_snip_shortcut_already_has_its_default_key(self, tmp_path):
        # Someone who rebound snipping to Ctrl+Alt+R before there was a
        # record shortcut keeps a key that means what they made it mean.
        setup_desktop.save_shortcut("Control+Alt+R", tmp_path)

        assert setup_desktop.load_record_shortcut(tmp_path) is None
        assert setup_desktop.load_shortcut(tmp_path) == "Control+Alt+R"

    def test_another_spelling_of_the_same_key_counts(self, tmp_path):
        setup_desktop.save_shortcut("<Primary><Alt>r", tmp_path)

        assert setup_desktop.load_record_shortcut(tmp_path) is None

    def test_one_the_user_set_is_kept_whatever_the_snip_shortcut_is(self, tmp_path):
        setup_desktop.save_shortcut("Control+Alt+R", tmp_path)
        setup_desktop.save_record_shortcut("Control+Alt+V", tmp_path)

        assert setup_desktop.load_record_shortcut(tmp_path) == "Control+Alt+V"

    def test_saving_it_leaves_the_snip_shortcut_alone(self, tmp_path):
        setup_desktop.save_shortcut("Super+Shift+X", tmp_path)

        setup_desktop.save_record_shortcut("Control+Alt+V", tmp_path)

        assert setup_desktop.load_shortcut(tmp_path) == "Super+Shift+X"

    def test_each_action_loads_its_own(self, tmp_path):
        setup_desktop.save_shortcut("Super+Shift+X", tmp_path)
        setup_desktop.save_record_shortcut("Control+Alt+V", tmp_path)

        assert setup_desktop.load_action_shortcut(setup_desktop.SNIP, tmp_path) == "Super+Shift+X"
        assert setup_desktop.load_action_shortcut(setup_desktop.RECORD, tmp_path) == "Control+Alt+V"


class TestShortcutClash:
    """One combination cannot be two shortcuts, and the one bound first has it."""

    def test_the_record_shortcut_cannot_be_the_snip_one(self, tmp_path):
        setup_desktop.save_shortcut("Super+Shift+X", tmp_path)

        problem = setup_desktop.shortcut_clash("Super+Shift+X", setup_desktop.RECORD, tmp_path)

        assert problem == "Shift+Super+X is already the Snipux shortcut."

    def test_the_snip_shortcut_gives_way_to_neither(self, tmp_path):
        for taken in ("Control+Alt+R", "Control+Alt+H"):
            assert setup_desktop.shortcut_clash(taken, setup_desktop.SNIP, tmp_path) is None

    @pytest.mark.parametrize(
        "taken, whose", [("Control+Alt+S", "shortcut"), ("Control+Alt+R", "record shortcut")]
    )
    def test_the_clothesline_shortcut_gives_way_to_both(self, tmp_path, taken, whose):
        problem = setup_desktop.shortcut_clash(taken, setup_desktop.HISTORY, tmp_path)

        assert problem == f"{taken} is already the Snipux {whose}."

    def test_spelling_does_not_hide_a_clash(self, tmp_path):
        problem = setup_desktop.shortcut_clash("<Alt><Primary>s", setup_desktop.RECORD, tmp_path)

        assert problem is not None

    def test_two_different_combinations_do_not_clash(self, tmp_path):
        assert setup_desktop.shortcut_clash("Control+Alt+V", setup_desktop.RECORD, tmp_path) is None
        assert setup_desktop.shortcut_clash("Control+Alt+V", setup_desktop.SNIP, tmp_path) is None

    def test_nothing_clashes_with_a_record_shortcut_that_is_off(self, tmp_path):
        setup_desktop.save_record_shortcut(None, tmp_path)

        assert (
            setup_desktop.shortcut_clash("Control+Alt+R", setup_desktop.HISTORY, tmp_path) is None
        )
