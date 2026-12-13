"""`config.json`: what each setting reads back as, and what a bad one does."""

import importlib
import inspect
import json
import os
import pkgutil
from pathlib import Path

import pytest

from snipux import config, setup_desktop
from snipux.config import store
from snipux.design import tokens

pytestmark = pytest.mark.usefixtures("never_touch_the_real_desktop")


class TestIntegrationRevision:
    def test_entries_from_before_the_record_count_as_revision_one(self, tmp_path):
        assert setup_desktop.load_integration_revision(tmp_path) == 1

    def test_a_saved_revision_is_read_back(self, tmp_path):
        assert setup_desktop.save_integration_revision(2, tmp_path)

        assert setup_desktop.load_integration_revision(tmp_path) == 2

    def test_a_corrupt_value_counts_as_revision_one(self, tmp_path):
        setup_desktop.config_path(tmp_path).parent.mkdir(parents=True, exist_ok=True)
        setup_desktop.config_path(tmp_path).write_text('{"integration_revision": "two"}')

        assert setup_desktop.load_integration_revision(tmp_path) == 1


class TestRemoveOwnFiles:
    """`--remove` leaves nothing of snipux's behind, and nothing of anyone
    else's gone."""

    def _populated(self, tmp_path):
        folder = setup_desktop.config_path(tmp_path).parent
        logo = tmp_path / "logo.png"
        logo.write_bytes(b"picture")
        assert setup_desktop.save_watermark_image(logo, tmp_path)
        for name in ("hide-list.txt", "crash.log", "snipux.log"):
            (folder / name).write_text("x", encoding="utf-8")
        return folder

    def test_every_file_snipux_keeps_goes_but_the_hide_list(self, tmp_path):
        folder = self._populated(tmp_path)

        setup_desktop.remove_own_files(tmp_path)

        left = [p.name for p in folder.rglob("*") if p.name != "logo.png"]
        assert left == ["hide-list.txt"], "the user wrote that one"
        assert (tmp_path / "logo.png").exists(), "only the copy is snipux's"

    def test_a_file_that_is_not_ours_stays(self, tmp_path):
        folder = self._populated(tmp_path)
        (folder / "notes.txt").write_text("mine", encoding="utf-8")

        setup_desktop.remove_own_files(tmp_path)

        assert (folder / "notes.txt").read_text(encoding="utf-8") == "mine"
        assert not (folder / "crash.log").exists()

    def test_the_folder_goes_when_nothing_else_is_in_it(self, tmp_path):
        folder = self._populated(tmp_path)
        (folder / "hide-list.txt").unlink()
        (tmp_path / "logo.png").unlink()        # in that folder only here

        setup_desktop.remove_own_files(tmp_path)

        assert not folder.exists()

    def test_the_log_is_not_written_again_by_removing_it(self, tmp_path, monkeypatch):
        folder = self._populated(tmp_path)
        (folder / "crash.log").unlink()
        (folder / "crash.log").mkdir()      # a file that cannot be unlinked

        setup_desktop.remove_own_files(tmp_path)

        assert not (folder / "snipux.log").exists()

    def test_nothing_there_is_no_failure(self, tmp_path):
        setup_desktop.remove_own_files(tmp_path / "never")


class TestShortcutConfig:
    """The remembered shortcut: `--setup --shortcut` binds and persists it,
    and every later `--setup` (every `install.sh` performs one) keeps it
    rather than reverting to the default.
    """

    def test_defaults_when_nothing_is_stored(self, tmp_path):
        assert setup_desktop.load_shortcut(tmp_path) == setup_desktop.DEFAULT_SHORTCUT

    def test_a_saved_shortcut_round_trips(self, tmp_path):
        assert setup_desktop.save_shortcut("Super+Shift+X", tmp_path)

        assert setup_desktop.load_shortcut(tmp_path) == "Super+Shift+X"

    def test_a_config_that_cannot_be_read_is_kept_not_written_over(self, tmp_path):
        # One stray comma, and the next write of any key -- the last
        # region, on every snip -- replaced the whole file with that key.
        path = setup_desktop.config_path(tmp_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        broken = '{"shortcut": "Super+Shift+X", "save_folder": "/pics",}'
        path.write_text(broken)

        assert setup_desktop.save_last_region((1, 2, 3, 4), tmp_path)

        kept = path.with_name("config.json.unreadable")
        assert kept.read_text() == broken
        assert json.loads(path.read_text()) == {"last_region": [1, 2, 3, 4]}

    def test_a_config_in_another_encoding_is_set_aside_not_raised(self, tmp_path):
        path = setup_desktop.config_path(tmp_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        written = '{"save_folder": "/home/me/Bilder/Fünf"}'.encode("utf-16")
        path.write_bytes(written)

        assert setup_desktop.load_shortcut(tmp_path) == setup_desktop.DEFAULT_SHORTCUT
        assert setup_desktop.save_last_region((1, 2, 3, 4), tmp_path)

        assert path.with_name("config.json.unreadable").read_bytes() == written

    def test_a_config_that_cannot_be_read_just_now_is_not_replaced(
        self, tmp_path, monkeypatch
    ):
        # Every setting was dropped for the one being saved.
        setup_desktop.save_shortcut("Super+Shift+X", tmp_path)
        path = setup_desktop.config_path(tmp_path)
        before = path.read_bytes()

        def refuse(self, *args, **kwargs):
            raise PermissionError("not just now")

        with monkeypatch.context() as patch:
            patch.setattr(Path, "read_text", refuse)
            assert setup_desktop.save_last_region((1, 2, 3, 4), tmp_path) is False

        assert path.read_bytes() == before
        assert not path.with_name("config.json.unreadable").exists()

    def test_one_that_cannot_be_set_aside_is_not_replaced_either(
        self, tmp_path, monkeypatch
    ):
        path = setup_desktop.config_path(tmp_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{ this is not json")

        def refuse(source, destination):
            raise OSError("no")

        monkeypatch.setattr(os, "replace", refuse)

        assert setup_desktop.save_last_region((1, 2, 3, 4), tmp_path) is False
        assert path.read_text() == "{ this is not json"

    def test_a_readable_config_is_never_set_aside(self, tmp_path):
        setup_desktop.save_shortcut("Super+Shift+X", tmp_path)

        setup_desktop.save_last_region((1, 2, 3, 4), tmp_path)

        path = setup_desktop.config_path(tmp_path)
        assert not path.with_name("config.json.unreadable").exists()
        assert setup_desktop.load_shortcut(tmp_path) == "Super+Shift+X"

    def test_a_write_that_fails_leaves_the_old_file_whole(self, tmp_path, monkeypatch):
        # Written beside and moved over: a write cut short used to leave
        # half a file, which then read as empty.
        setup_desktop.save_shortcut("Super+Shift+X", tmp_path)
        path = setup_desktop.config_path(tmp_path)
        before = path.read_text()

        def refuse(source, destination):
            raise OSError("disk full")

        monkeypatch.setattr(os, "replace", refuse)

        assert setup_desktop.save_last_region((1, 2, 3, 4), tmp_path) is False

        assert path.read_text() == before
        assert [entry.name for entry in path.parent.iterdir()] == ["config.json"]

    def test_a_corrupt_config_falls_back_to_the_default(self, tmp_path):
        # A broken config must never be able to fail --setup, which
        # install.sh runs on every install.
        path = setup_desktop.config_path(tmp_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{ this is not json")

        assert setup_desktop.load_shortcut(tmp_path) == setup_desktop.DEFAULT_SHORTCUT

    def test_a_stored_value_that_no_longer_validates_is_ignored(self, tmp_path):
        path = setup_desktop.config_path(tmp_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"shortcut": "not a shortcut at all"}')

        assert setup_desktop.load_shortcut(tmp_path) == setup_desktop.DEFAULT_SHORTCUT

    def test_saving_preserves_other_keys_in_the_document(self, tmp_path):
        path = setup_desktop.config_path(tmp_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"something_else": 42}')

        setup_desktop.save_shortcut("Alt+Print", tmp_path)

        import json

        assert json.loads(path.read_text()) == {
            "something_else": 42,
            "shortcut": "Alt+Print",
        }

    def test_forget_removes_the_file(self, tmp_path):
        setup_desktop.save_shortcut("Alt+Print", tmp_path)

        assert setup_desktop.forget_shortcut(tmp_path)
        assert not setup_desktop.config_path(tmp_path).exists()

    def test_forget_is_a_no_op_when_nothing_was_stored(self, tmp_path):
        assert setup_desktop.forget_shortcut(tmp_path) is False


class TestSetupComplete:
    """SNX-95: the record that lets a later launch tell "already set up"
    apart from "never has been", so it can skip redoing desktop
    integration -- without rewriting anything -- instead of running it on
    every single startup.
    """

    def test_defaults_to_false_when_nothing_is_stored(self, tmp_path):
        assert setup_desktop.load_setup_complete(tmp_path) is False

    def test_a_saved_value_round_trips(self, tmp_path):
        assert setup_desktop.save_setup_complete(True, tmp_path)

        assert setup_desktop.load_setup_complete(tmp_path) is True

    def test_saving_preserves_other_keys_in_the_document(self, tmp_path):
        setup_desktop.save_shortcut("Alt+Print", tmp_path)

        setup_desktop.save_setup_complete(True, tmp_path)

        assert setup_desktop.load_shortcut(tmp_path) == "Alt+Print"
        assert setup_desktop.load_setup_complete(tmp_path) is True

    def test_a_corrupt_config_is_treated_as_not_set_up(self, tmp_path):
        # A broken config must not be able to make setup silently skip
        # itself forever -- the same "never fail --setup" care
        # load_shortcut() already takes on the same file.
        path = setup_desktop.config_path(tmp_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{ this is not json")

        assert setup_desktop.load_setup_complete(tmp_path) is False


class TestShortcutValidation:
    """gsettings accepts any string and silently never fires a binding it
    cannot parse -- exactly the invisible failure this feature exists to
    escape -- so bad input is caught here instead.
    """

    @pytest.mark.parametrize(
        "accelerator",
        [
            "Control+Alt+S",         # the canonical form
            "Super+Shift+X",
            "<Super><Shift>x",       # gsettings' form, accepted on the way in
            "<Alt>Print",
            "<Primary><Alt>p",       # GNOME's other spelling of Control
            "ctrl+alt+t",
        ],
    )
    def test_accepts_every_spelling_that_names_a_real_combination(self, accelerator):
        assert setup_desktop.validate_shortcut(accelerator) is None

    @pytest.mark.parametrize("print_screen", ["Print", "PRINT", "print"])
    def test_print_screen_needs_no_modifier(self, print_screen):
        assert setup_desktop.validate_shortcut(print_screen) is None
        assert setup_desktop.normalise_shortcut(print_screen) == "Print"

    @pytest.mark.parametrize("bare", ["F9", "S", "Home"])
    def test_rejects_a_key_with_no_modifier(self, bare):
        # It would swallow that key desktop-wide.
        problem = setup_desktop.validate_shortcut(bare)

        assert problem is not None and "modifier" in problem

    @pytest.mark.parametrize("bad", ["", "   ", "<Super> x", "nonsense+", "Ctrl+"])
    def test_rejects_malformed_input(self, bad):
        assert setup_desktop.validate_shortcut(bad) is not None


class TestShortcutNormalisation:
    """One spelling to reason about: whatever a shortcut arrives as -- typed,
    recorded, or read back from GNOME -- it normalises to `Control+Alt+S`.
    That is what lets the conflict check compare them at all.
    """

    @pytest.mark.parametrize(
        "given,expected",
        [
            ("Control+Alt+S", "Control+Alt+S"),
            ("<Control><Alt>s", "Control+Alt+S"),
            ("<Primary><Alt>s", "Control+Alt+S"),
            ("ctrl+alt+s", "Control+Alt+S"),
            ("<Alt>Print", "Alt+Print"),
        ],
    )
    def test_every_spelling_lands_on_one(self, given, expected):
        assert setup_desktop.normalise_shortcut(given) == expected

    def test_modifier_order_is_fixed_regardless_of_input_order(self):
        # Control, Alt, Shift, Super -- a permutation would quietly miss a
        # real clash, since the conflict check compares these strings.
        assert setup_desktop.normalise_shortcut("Shift+Control+S") == "Control+Shift+S"
        assert setup_desktop.normalise_shortcut("Super+Alt+S") == "Alt+Super+S"

    @pytest.mark.parametrize(
        "given,expected",
        [
            ("Control+Alt+S", "<Control><Alt>s"),
            ("Super+Shift+X", "<Shift><Super>x"),
            ("Alt+Print", "<Alt>Print"),
        ],
    )
    def test_gsettings_gets_its_own_spelling(self, given, expected):
        assert setup_desktop.to_gsettings(given) == expected


class TestHumanShortcut:
    @pytest.mark.parametrize(
        "accelerator,expected",
        [
            ("<Super><Shift>s", "Shift+Super+S"),
            ("<Control><Alt>s", "Control+Alt+S"),
            ("<Alt>Print", "Alt+Print"),
            ("Control+Alt+S", "Control+Alt+S"),
        ],
    )
    def test_renders_the_way_docs_and_settings_panels_do(self, accelerator, expected):
        assert setup_desktop.human_shortcut(accelerator) == expected


class TestAfterCaptureRenames:
    """`clip` and `file` were two names for one behaviour, and both are
    now `edit`. A stored copy of either has to keep behaving the same.
    """

    @pytest.mark.parametrize("stored", ["clip", "file"])
    def test_the_old_destination_names_read_back_as_edit(self, tmp_path, stored):
        setup_desktop.save_after_capture(stored, tmp_path)

        assert setup_desktop.load_after_capture(tmp_path) == "edit"

    @pytest.mark.parametrize("stored", ["clip", "file"])
    def test_neither_old_name_turns_the_review_window_on(self, tmp_path, stored):
        # `app` asks only this question of the setting, and the answer
        # for both of these was, and stays, no.
        setup_desktop.save_after_capture(stored, tmp_path)

        assert setup_desktop.load_review_window(tmp_path) is False

    def test_review_is_untouched_by_the_rename(self, tmp_path):
        setup_desktop.save_after_capture("review", tmp_path)

        assert setup_desktop.load_after_capture(tmp_path) == "review"
        assert setup_desktop.load_review_window(tmp_path) is True

    def test_nothing_stored_still_means_annotate_in_place(self, tmp_path):
        # Not `instant`: that would finish an upgrading user's next snip
        # before they saw it, off a setting they never touched.
        assert setup_desktop.load_after_capture(tmp_path) == "edit"

    def test_turning_the_review_window_off_lands_on_the_default(self, tmp_path):
        setup_desktop.save_review_window(False, tmp_path)

        assert setup_desktop.load_after_capture(tmp_path) == tokens.AFTER_DEFAULT

    def test_an_unknown_value_falls_back_rather_than_being_trusted(self, tmp_path):
        setup_desktop.save_after_capture("nonsense", tmp_path)

        assert setup_desktop.load_after_capture(tmp_path) == "edit"


class TestInstantSaves:
    """SNX-111: `load_instant_saves` is what lets `instant` write a file
    instead of copying -- the "Save silently" destination the "then" menu
    rename (clip/file -> edit) otherwise had no way left to reach.
    """

    def test_nothing_stored_means_instant_still_copies(self, tmp_path):
        # The default has to stay what `instant` already does, since an
        # upgrading user who never opens Settings must see no change.
        assert setup_desktop.load_instant_saves(tmp_path) is False

    def test_round_trips_through_save_and_load(self, tmp_path):
        setup_desktop.save_instant_saves(True, tmp_path)

        assert setup_desktop.load_instant_saves(tmp_path) is True

    def test_turning_it_off_again_is_not_stuck_on(self, tmp_path):
        setup_desktop.save_instant_saves(True, tmp_path)
        setup_desktop.save_instant_saves(False, tmp_path)

        assert setup_desktop.load_instant_saves(tmp_path) is False

    def test_the_old_dead_always_copy_key_is_not_read_as_this_one(self, tmp_path):
        # `always_copy` was written by Settings and read by no one --
        # wiring a new key for the real preference must not accidentally
        # resurrect the old one's stored value, and a config still
        # carrying it from before this ticket must load without error.
        setup_desktop.config_path(tmp_path).parent.mkdir(parents=True, exist_ok=True)
        setup_desktop.config_path(tmp_path).write_text('{"always_copy": true}')

        assert setup_desktop.load_instant_saves(tmp_path) is False


class TestReuseLastRegionPreference:
    """The whole user-facing surface of the Last region feature: one
    checkbox in Settings, off by default.
    """

    def test_off_unless_asked_for(self, tmp_path):
        # Pre-selecting an area the user did not ask for this time changes
        # what the first frame of a snip means -- never a default.
        assert setup_desktop.load_reuse_last_region(tmp_path) is False

    def test_round_trips_through_save_and_load(self, tmp_path):
        setup_desktop.save_reuse_last_region(True, tmp_path)

        assert setup_desktop.load_reuse_last_region(tmp_path) is True

    def test_turning_it_off_again_is_not_stuck_on(self, tmp_path):
        setup_desktop.save_reuse_last_region(True, tmp_path)
        setup_desktop.save_reuse_last_region(False, tmp_path)

        assert setup_desktop.load_reuse_last_region(tmp_path) is False

    def test_a_junk_value_reads_as_off(self, tmp_path):
        setup_desktop.config_path(tmp_path).parent.mkdir(parents=True, exist_ok=True)
        setup_desktop.config_path(tmp_path).write_text('{"reuse_last_region": "yes"}')

        assert setup_desktop.load_reuse_last_region(tmp_path) is False

    def test_it_is_independent_of_the_remembered_rectangle(self, tmp_path):
        # Two separate keys: the preference survives a rectangle being
        # replaced, and a rectangle survives the preference being toggled.
        setup_desktop.save_reuse_last_region(True, tmp_path)

        setup_desktop.save_last_region((1, 2, 3, 4), tmp_path)

        assert setup_desktop.load_reuse_last_region(tmp_path) is True
        assert setup_desktop.load_last_region(tmp_path) == (1, 2, 3, 4)


class TestLastRegionPersistence:
    """The rectangle the chooser's `Last region` mode recaptures. Persisted
    because autostart means the process a user reaches for in the morning is
    a fresh one -- an in-memory-only rectangle would be empty at exactly the
    moment they would most like yesterday's region back.
    """

    def test_nothing_stored_means_the_mode_has_nothing_to_offer(self, tmp_path):
        assert setup_desktop.load_last_region(tmp_path) is None

    def test_round_trips_through_save_and_load(self, tmp_path):
        setup_desktop.save_last_region((-1720, 300, 640, 480), tmp_path)

        assert setup_desktop.load_last_region(tmp_path) == (-1720, 300, 640, 480)

    def test_a_negative_origin_survives(self, tmp_path):
        # A monitor mounted left of or above the primary gives the virtual
        # desktop a negative origin, so this is an ordinary rectangle, not
        # an edge case -- and an `abs()` anywhere in the round trip would
        # move it a whole monitor.
        setup_desktop.save_last_region((-3000, -1440, 800, 600), tmp_path)

        assert setup_desktop.load_last_region(tmp_path) == (-3000, -1440, 800, 600)

    def test_the_newest_region_replaces_the_last_one(self, tmp_path):
        setup_desktop.save_last_region((0, 0, 100, 100), tmp_path)
        setup_desktop.save_last_region((50, 60, 700, 800), tmp_path)

        assert setup_desktop.load_last_region(tmp_path) == (50, 60, 700, 800)

    @pytest.mark.parametrize(
        "stored",
        [
            '{"last_region": [1, 2, 3]}',           # too few values
            '{"last_region": [1, 2, 3, 4, 5]}',     # too many
            '{"last_region": "600x400"}',           # not a list at all
            '{"last_region": [1, 2, "wide", 4]}',   # a value that is not a number
            '{"last_region": [1, 2, 0, 400]}',      # nothing can be captured from it
            '{"last_region": [1, 2, 640, -480]}',   # nor from a negative extent
            '{"last_region": [true, true, true, true]}',  # bool is an int subclass
            '{"last_region": [1, 2, Infinity, 4]}',
            '{"last_region": [NaN, 2, 3, 4]}',
        ],
    )
    def test_an_entry_that_is_not_a_rectangle_leaves_the_mode_unavailable(
        self, tmp_path, stored
    ):
        # A hand-edited or truncated config must leave the mode simply
        # unavailable, never raise into the chooser that reads it.
        setup_desktop.config_path(tmp_path).parent.mkdir(parents=True, exist_ok=True)
        setup_desktop.config_path(tmp_path).write_text(stored)

        assert setup_desktop.load_last_region(tmp_path) is None


class TestRecentCapturesPersistence:
    """The tray's Recent section (#85): the last few files snipux has
    written, newest first. Persisted for the same reason `last_region` is
    -- autostart means the process reached for in the morning is a fresh
    one.
    """

    def test_nothing_stored_means_an_empty_list(self, tmp_path):
        assert setup_desktop.load_recent_captures(tmp_path) == []

    def test_round_trips_through_add_and_load(self, tmp_path):
        setup_desktop.add_recent_capture(Path("/tmp/one.png"), tmp_path)

        assert setup_desktop.load_recent_captures(tmp_path) == [Path("/tmp/one.png")]

    def test_newest_first(self, tmp_path):
        setup_desktop.add_recent_capture(Path("/tmp/one.png"), tmp_path)
        setup_desktop.add_recent_capture(Path("/tmp/two.webm"), tmp_path)
        setup_desktop.add_recent_capture(Path("/tmp/three.png"), tmp_path)

        assert setup_desktop.load_recent_captures(tmp_path) == [
            Path("/tmp/three.png"),
            Path("/tmp/two.webm"),
            Path("/tmp/one.png"),
        ]

    def test_capped_at_the_max(self, tmp_path):
        for index in range(setup_desktop.RECENT_CAPTURES_MAX + 3):
            setup_desktop.add_recent_capture(Path(f"/tmp/{index}.png"), tmp_path)

        loaded = setup_desktop.load_recent_captures(tmp_path)

        assert len(loaded) == setup_desktop.RECENT_CAPTURES_MAX
        # The newest ones survive, not the oldest.
        assert loaded[0] == Path(f"/tmp/{setup_desktop.RECENT_CAPTURES_MAX + 2}.png")

    def test_re_adding_an_existing_entry_moves_it_to_the_front_without_duplicating(
        self, tmp_path
    ):
        setup_desktop.add_recent_capture(Path("/tmp/one.png"), tmp_path)
        setup_desktop.add_recent_capture(Path("/tmp/two.png"), tmp_path)
        setup_desktop.add_recent_capture(Path("/tmp/one.png"), tmp_path)

        assert setup_desktop.load_recent_captures(tmp_path) == [
            Path("/tmp/one.png"),
            Path("/tmp/two.png"),
        ]

    @pytest.mark.parametrize(
        "stored",
        [
            '{"recent_captures": "not-a-list"}',
            '{"recent_captures": [1, 2, 3]}',
            '{"recent_captures": [null, "/tmp/ok.png"]}',
        ],
    )
    def test_a_malformed_entry_leaves_the_list_short_or_empty_never_raising(
        self, tmp_path, stored
    ):
        setup_desktop.config_path(tmp_path).parent.mkdir(parents=True, exist_ok=True)
        setup_desktop.config_path(tmp_path).write_text(stored)

        setup_desktop.load_recent_captures(tmp_path)  # must not raise

    def test_a_non_list_value_is_dropped_entirely(self, tmp_path):
        setup_desktop.config_path(tmp_path).parent.mkdir(parents=True, exist_ok=True)
        setup_desktop.config_path(tmp_path).write_text('{"recent_captures": "not-a-list"}')

        assert setup_desktop.load_recent_captures(tmp_path) == []

    def test_a_non_string_entry_is_skipped_but_its_siblings_survive(self, tmp_path):
        setup_desktop.config_path(tmp_path).parent.mkdir(parents=True, exist_ok=True)
        setup_desktop.config_path(tmp_path).write_text(
            '{"recent_captures": [1, "/tmp/ok.png", null]}'
        )

        assert setup_desktop.load_recent_captures(tmp_path) == [Path("/tmp/ok.png")]

    def test_saving_recent_captures_leaves_other_settings_alone(self, tmp_path):
        setup_desktop.save_last_region((10, 20, 30, 40), tmp_path)

        setup_desktop.add_recent_capture(Path("/tmp/one.png"), tmp_path)

        assert setup_desktop.load_last_region(tmp_path) == (10, 20, 30, 40)


class TestBarPositionPersistence:
    """Where the stills bar goes when a selection leaves it no room (#50): the
    monitor, named relative to the selection's, and two fractions of the room
    the bar can travel there -- so the place means the same thing on a
    monitor of another size -- and anything unreadable is automatic
    placement.
    """

    OWN = setup_desktop.BAR_ON_OWN_MONITOR
    OTHER = setup_desktop.BAR_ON_OTHER_MONITOR

    def _write(self, tmp_path, stored: str) -> None:
        setup_desktop.config_path(tmp_path).parent.mkdir(parents=True, exist_ok=True)
        setup_desktop.config_path(tmp_path).write_text(stored)

    def _save(self, tmp_path, monitor: str, spot) -> None:
        setup_desktop.save_bar_position(setup_desktop.BarPosition(monitor, spot), tmp_path)

    def test_nothing_stored_means_automatic_placement(self, tmp_path):
        assert setup_desktop.load_bar_position(tmp_path) is None

    @pytest.mark.parametrize("monitor", [OWN, OTHER])
    def test_round_trips_through_save_and_load(self, tmp_path, monitor):
        self._save(tmp_path, monitor, (0.25, 0.8))

        assert setup_desktop.load_bar_position(tmp_path) == (monitor, (0.25, 0.8))

    def test_it_is_written_naming_its_monitor(self, tmp_path):
        self._save(tmp_path, self.OTHER, (0.0, 0.5))

        stored = json.loads(setup_desktop.config_path(tmp_path).read_text())

        assert stored["bar_position"] == {"monitor": "other", "spot": [0.0, 0.5]}

    @pytest.mark.parametrize("spot", [(0.0, 0.0), (1.0, 1.0), (0, 1)])
    def test_both_ends_of_the_range_are_places(self, tmp_path, spot):
        self._save(tmp_path, self.OTHER, spot)

        assert setup_desktop.load_bar_position(tmp_path) == (
            self.OTHER,
            tuple(map(float, spot)),
        )

    def test_a_save_out_of_range_is_clamped_so_it_still_reads_back(self, tmp_path):
        self._save(tmp_path, self.OWN, (1.4, -0.2))

        assert setup_desktop.load_bar_position(tmp_path) == (self.OWN, (1.0, 0.0))

    def test_a_save_naming_a_monitor_it_does_not_know_is_refused(self, tmp_path):
        # A caller's mistake, not a user's: written, it would only read back
        # as automatic placement, and the drag that wrote it would be lost.
        with pytest.raises(ValueError):
            self._save(tmp_path, "left", (0.5, 0.5))

        assert setup_desktop.load_bar_position(tmp_path) is None

    def test_the_newest_position_replaces_the_last_one(self, tmp_path):
        self._save(tmp_path, self.OWN, (0.1, 0.1))
        self._save(tmp_path, self.OTHER, (0.9, 0.4))

        assert setup_desktop.load_bar_position(tmp_path) == (self.OTHER, (0.9, 0.4))

    def test_it_leaves_every_other_setting_alone(self, tmp_path):
        setup_desktop.save_last_region((1, 2, 3, 4), tmp_path)

        self._save(tmp_path, self.OTHER, (0.5, 0.5))

        assert setup_desktop.load_last_region(tmp_path) == (1, 2, 3, 4)

    @pytest.mark.parametrize("stored", ["[0.25, 1]", "[0.0, 0.0]"])
    def test_the_first_form_reads_as_a_place_on_the_selections_own_monitor(
        self, tmp_path, stored
    ):
        # A bare [x, y], written before the bar could go to another monitor,
        # when the selection's own was the only one a drag could put it on.
        self._write(tmp_path, f'{{"bar_position": {stored}}}')

        position = setup_desktop.load_bar_position(tmp_path)

        assert position == (self.OWN, tuple(float(value) for value in json.loads(stored)))

    @pytest.mark.parametrize(
        "stored",
        [
            # The first form, [x, y].
            '{"bar_position": [0.5]}',                   # too few values
            '{"bar_position": [0.5, 0.5, 0.5]}',         # too many
            '{"bar_position": "bottom right"}',          # not a list or an object
            '{"bar_position": {"x": 0.5, "y": 0.5}}',    # an object with neither key
            '{"bar_position": null}',
            '{"bar_position": [0.5, "low"]}',            # a value that is not a number
            '{"bar_position": [true, false]}',           # bool is an int subclass
            '{"bar_position": [1.5, 0.5]}',              # past the room's far end
            '{"bar_position": [0.5, -0.1]}',             # before its near end
            '{"bar_position": [NaN, 0.5]}',              # json reads these happily
            '{"bar_position": [0.5, Infinity]}',
            '{"bar_position": [0.5, 0.5',                # truncated document
            # The current form, {"monitor": ..., "spot": [x, y]}.
            '{"bar_position": {"monitor": "other"}}',                        # no spot
            '{"bar_position": {"spot": [0.5, 0.5]}}',                        # no monitor
            '{"bar_position": {"monitor": "left", "spot": [0.5, 0.5]}}',     # not a monitor it names
            '{"bar_position": {"monitor": 1, "spot": [0.5, 0.5]}}',
            '{"bar_position": {"monitor": ["other"], "spot": [0.5, 0.5]}}',
            '{"bar_position": {"monitor": null, "spot": [0.5, 0.5]}}',
            '{"bar_position": {"monitor": "other", "spot": [0.5, 1.5]}}',    # past the far end
            '{"bar_position": {"monitor": "other", "spot": [0.5, "low"]}}',
            '{"bar_position": {"monitor": "other", "spot": [true, 0.5]}}',
            '{"bar_position": {"monitor": "other", "spot": [NaN, 0.5]}}',
            '{"bar_position": {"monitor": "other", "spot": [0.5]}}',
            '{"bar_position": {"monitor": "own", "spot": {"x": 0.5, "y": 0.5}}}',
            '{"bar_position": {"monitor": "own", "spot": null}}',
        ],
    )
    def test_an_entry_that_is_not_a_position_means_automatic_placement(
        self, tmp_path, stored
    ):
        # A hand-edited or truncated config must leave the bar placed as it
        # always was, never raise into the capture that reads it.
        self._write(tmp_path, stored)

        assert setup_desktop.load_bar_position(tmp_path) is None

    def test_saving_a_region_leaves_other_settings_alone(self, tmp_path):
        setup_desktop.save_shortcut("<Super>x", tmp_path)

        setup_desktop.save_last_region((10, 20, 30, 40), tmp_path)

        assert setup_desktop.load_shortcut(tmp_path) == "<Super>x"


class TestPreviewFilename:
    """The name a pattern makes must be one a file can have."""

    def _name(self, pattern):
        path = Path(setup_desktop.preview_filename("/somewhere", pattern))
        assert path.parent == Path("/somewhere")
        return path.name

    @pytest.mark.parametrize("pattern", ["%x", "%X", "%D", "%T", "%c", "a %c", "%w b", "%H%M%S%%c"])
    def test_no_directive_adds_a_folder_or_a_colon(self, pattern):
        assert not set(self._name(pattern)) & set("/\\:")

    def test_the_retired_tokens_are_dropped(self):
        assert self._name("Shot %c%w end") == "Shot  end.png"
        assert self._name("Shot %c") == "Shot.png"

    def test_an_escaped_percent_is_not_a_token(self):
        assert self._name("%%c") == "%c.png"

    @pytest.mark.parametrize("pattern", ["", "%c", " %w "])
    def test_a_pattern_with_nothing_left_uses_the_default(self, pattern):
        assert self._name(pattern).startswith("Screenshot from 2")

    def test_a_pattern_may_still_name_a_folder_of_its_own(self):
        assert setup_desktop.preview_filename("/somewhere", "mine/shot") == str(
            Path("/somewhere/mine/shot.png")
        )

    def test_settings_offers_no_token_that_means_something_else(self):
        offered = [token for token, _label in tokens.FILENAME_TOKENS]
        assert not set(offered) & {"%c", "%w"}

    def test_a_directive_strftime_refuses_is_left_as_typed(self):
        # Windows' strftime raises on these; Linux's passes them through.
        assert self._name("shot %Q 5%") == "shot %Q 5%.png"


class TestRecordingDestinationPersistence:
    """Recording's folder, filename pattern and destination.

    All three are new: recordings used to borrow the stills folder and the
    stills filename pattern outright, which put videos in ~/Pictures/snipux
    named "Screenshot from ....mp4", and the destination could only be set
    on the chooser per-capture with nothing to default it from.
    """

    def test_the_default_recording_folder_is_not_the_stills_one(self, tmp_path):
        assert (
            setup_desktop.default_recording_folder()
            != setup_desktop.default_save_folder()
        )
        assert setup_desktop.default_recording_folder().parent.name == "Videos"

    def test_nothing_stored_means_the_default_folder(self, tmp_path):
        assert (
            setup_desktop.load_recording_folder(tmp_path)
            == setup_desktop.default_recording_folder()
        )

    def test_folder_round_trips(self, tmp_path):
        setup_desktop.save_recording_folder(tmp_path / "clips", tmp_path)

        assert setup_desktop.load_recording_folder(tmp_path) == tmp_path / "clips"

    def test_the_default_filename_pattern_says_recording_not_screenshot(self, tmp_path):
        pattern = setup_desktop.load_recording_filename_pattern(tmp_path)

        assert pattern == tokens.RECORDING_FILENAME_DEFAULT
        assert "Recording" in pattern
        assert "Screenshot" not in pattern

    def test_filename_pattern_round_trips(self, tmp_path):
        setup_desktop.save_recording_filename_pattern("Clip %Y", tmp_path)

        assert setup_desktop.load_recording_filename_pattern(tmp_path) == "Clip %Y"

    def test_setting_the_recording_folder_leaves_the_stills_folder_alone(self, tmp_path):
        setup_desktop.save_recording_folder(tmp_path / "clips", tmp_path)
        setup_desktop.save_recording_filename_pattern("Clip %Y", tmp_path)

        assert setup_desktop.load_save_folder(tmp_path) != tmp_path / "clips"
        assert setup_desktop.load_filename_pattern(tmp_path) != "Clip %Y"

    def test_nothing_stored_means_the_documented_destination(self, tmp_path):
        assert setup_desktop.load_recording_after(tmp_path) == tokens.RECORD_AFTER_DEFAULT

    def test_destination_round_trips(self, tmp_path):
        setup_desktop.save_recording_after("save", tmp_path)

        assert setup_desktop.load_recording_after(tmp_path) == "save"

    def test_an_unknown_stored_destination_falls_back_rather_than_being_trusted(
        self, tmp_path
    ):
        # "edit"/"review" are stills-only ids; nothing downstream of
        # `_land_recording` knows what to do with one, and treating an
        # unrecognised value as a destination would silently mean "not
        # instant", i.e. save, for a user who never asked to save.
        setup_desktop.config_path(tmp_path).parent.mkdir(parents=True, exist_ok=True)
        setup_desktop.config_path(tmp_path).write_text('{"recording_after": "review"}')

        assert setup_desktop.load_recording_after(tmp_path) == tokens.RECORD_AFTER_DEFAULT


class TestRecordingFrameRatePersistence:
    """SNX-124 ticket 9: `GnomeScreencastBackend` reads this back to build
    its `framerate` D-Bus option; `WindowsRecorderBackend` never does (its
    own docstring explains why -- frames keep their own capture times).
    """

    def test_nothing_stored_means_the_documented_default(self, tmp_path):
        assert (
            setup_desktop.load_recording_frame_rate(tmp_path)
            == tokens.RECORDING_FRAME_RATE_DEFAULT
        )

    def test_round_trips_through_save_and_load(self, tmp_path):
        setup_desktop.save_recording_frame_rate(24, tmp_path)

        assert setup_desktop.load_recording_frame_rate(tmp_path) == 24

    def test_match_the_monitor_is_kept(self, tmp_path):
        setup_desktop.save_recording_frame_rate(0, tmp_path)

        assert setup_desktop.load_recording_frame_rate(tmp_path) == 0

    @pytest.mark.parametrize("stored", ['"fast"', "true", "-30", "1e9", "1" + "0" * 40])
    def test_what_is_not_a_frame_rate_falls_back_rather_than_being_trusted(
        self, tmp_path, stored
    ):
        setup_desktop.config_path(tmp_path).parent.mkdir(parents=True, exist_ok=True)
        setup_desktop.config_path(tmp_path).write_text(f'{{"recording_frame_rate": {stored}}}')

        assert (
            setup_desktop.load_recording_frame_rate(tmp_path)
            == tokens.RECORDING_FRAME_RATE_DEFAULT
        )


class TestRecordingDrawCursorPersistence:
    """SNX-124 ticket 9: the other new recording row -- read by
    `GnomeScreencastBackend`'s `draw-cursor` D-Bus option, never by
    `WindowsRecorderBackend` (`QScreenCapture` exposes no such toggle).
    """

    def test_nothing_stored_defaults_to_true(self, tmp_path):
        # Unlike most switches here, an upgrading user who never opens
        # Settings must keep seeing the cursor exactly as before this
        # setting existed -- off-by-default would silently change existing
        # recordings' contents.
        assert setup_desktop.load_recording_draw_cursor(tmp_path) is True

    def test_round_trips_through_save_and_load(self, tmp_path):
        setup_desktop.save_recording_draw_cursor(False, tmp_path)

        assert setup_desktop.load_recording_draw_cursor(tmp_path) is False

    def test_turning_it_back_on_is_not_stuck_off(self, tmp_path):
        setup_desktop.save_recording_draw_cursor(False, tmp_path)
        setup_desktop.save_recording_draw_cursor(True, tmp_path)

        assert setup_desktop.load_recording_draw_cursor(tmp_path) is True


class TestOpeningToolPersistence:
    """The tool the stills bar opens with: Settings' choice, or the last one
    a snip ended on when "Remember my last tool" is on."""

    def test_nothing_stored_opens_with_the_pen(self, tmp_path):
        # What the bar always armed before this was a setting.
        assert setup_desktop.load_default_tool(tmp_path) == "pen"
        assert setup_desktop.load_opening_tool(tmp_path) == "pen"

    def test_the_chosen_tool_round_trips(self, tmp_path):
        setup_desktop.save_default_tool("arrow", tmp_path)

        assert setup_desktop.load_default_tool(tmp_path) == "arrow"
        assert setup_desktop.load_opening_tool(tmp_path) == "arrow"

    def test_no_tool_is_a_choice_of_its_own(self, tmp_path):
        setup_desktop.save_default_tool(tokens.OPENING_TOOL_NONE, tmp_path)

        assert setup_desktop.load_opening_tool(tmp_path) == tokens.OPENING_TOOL_NONE

    @pytest.mark.parametrize("stored", ["eraser", "eyedropper", "crop", 7, None])
    def test_something_the_bar_cannot_open_with_falls_back_to_the_pen(
        self, tmp_path, stored
    ):
        store.write("default_tool", stored, tmp_path)

        assert setup_desktop.load_default_tool(tmp_path) == "pen"
        assert setup_desktop.load_opening_tool(tmp_path) == "pen"

    def test_the_last_tool_is_ignored_unless_remembering_is_on(self, tmp_path):
        setup_desktop.save_default_tool("text", tmp_path)
        setup_desktop.save_last_tool("blur", tmp_path)

        assert setup_desktop.load_opening_tool(tmp_path) == "text"

    def test_remembering_opens_with_the_last_tool(self, tmp_path):
        setup_desktop.save_default_tool("text", tmp_path)
        setup_desktop.save_last_tool("blur", tmp_path)
        setup_desktop.save_remember_tool(True, tmp_path)

        assert setup_desktop.load_opening_tool(tmp_path) == "blur"

    def test_remembering_with_no_last_tool_yet_uses_the_chosen_one(self, tmp_path):
        setup_desktop.save_default_tool("text", tmp_path)
        setup_desktop.save_remember_tool(True, tmp_path)

        assert setup_desktop.load_opening_tool(tmp_path) == "text"


class TestLastStamp:
    def test_with_none_picked_yet_it_is_the_check_mark(self, tmp_path):
        assert setup_desktop.load_last_stamp(tmp_path) == "check"

    def test_the_one_picked_is_kept(self, tmp_path):
        assert setup_desktop.save_last_stamp("todo", tmp_path)

        assert setup_desktop.load_last_stamp(tmp_path) == "todo"

    @pytest.mark.parametrize("stored", ["smiley", 3, None, ["check"]])
    def test_a_stamp_there_is_not_is_the_check_mark(self, tmp_path, stored):
        store.write("last_stamp", stored, tmp_path)

        assert setup_desktop.load_last_stamp(tmp_path) == "check"


class TestStyleDefaultsPersistence:
    """The default ink and each tool's own defaults, from Settings ->
    Annotation."""

    def test_nothing_stored_is_each_tools_own(self, tmp_path):
        assert setup_desktop.load_default_ink(tmp_path) is None
        assert setup_desktop.load_tool_defaults(tmp_path) == {}
        assert setup_desktop.load_style_defaults(tmp_path) == (None, {})

    def test_the_default_ink_round_trips_lowercased(self, tmp_path):
        setup_desktop.save_default_ink("#FF8800", tmp_path)

        assert setup_desktop.load_default_ink(tmp_path) == "#ff8800"

    @pytest.mark.parametrize("stored", ["red", "#ff88", "ff8800", 7, None, ["#ff8800"]])
    def test_a_default_ink_that_is_not_a_colour_is_none(self, tmp_path, stored):
        store.write("default_ink", stored, tmp_path)

        assert setup_desktop.load_default_ink(tmp_path) is None

    def test_tool_defaults_round_trip(self, tmp_path):
        defaults = {"rect": {"color": "#00ff00", "dash": "dotted", "fill": "both", "size": 9},
                    "blur": {"strength": 15},
                    "highlighter": {"snap": "free"}}

        setup_desktop.save_tool_defaults(defaults, tmp_path)

        assert setup_desktop.load_tool_defaults(tmp_path) == defaults

    def test_only_what_a_tools_popover_offers_is_kept(self, tmp_path):
        # A hand-edited config, or one from before a tool lost a section,
        # loses what no longer means anything instead of breaking the
        # overlay that reads it.
        store.write("tool_defaults", {
            "pen": {"size": 12, "fill": "both", "dash": "dotted"},   # pen has no fill or line
            "blackout": {"color": "#000000"},                        # nothing to set at all
            "rect": {"size": 400, "dash": "wavy", "color": "blue"},  # all out of range
            "eraser": {"size": 3},
            "no-such-tool": {"size": 3},
            "arrow": "not a dict",
        }, tmp_path)

        assert setup_desktop.load_tool_defaults(tmp_path) == {"pen": {"size": 12}}

    def test_a_size_that_is_a_bool_is_not_a_size(self, tmp_path):
        store.write("tool_defaults", {"pen": {"size": True}}, tmp_path)

        assert setup_desktop.load_tool_defaults(tmp_path) == {}

    def test_style_defaults_read_both_at_once(self, tmp_path):
        setup_desktop.save_default_ink("#ff8800", tmp_path)
        setup_desktop.save_tool_defaults({"pen": {"size": 12}}, tmp_path)

        assert setup_desktop.load_style_defaults(tmp_path) == ("#ff8800", {"pen": {"size": 12}})


class TestAFileEditedByHand:
    """Any value under any key: a setting that makes no sense is its default,
    and reading the others goes on working."""

    KEYS = (
        "after_capture", "bar_position", "default_ink", "default_tool",
        "editor_sidebar", "filename_pattern", "hide_sensitive",
        "hints_enabled", "instant_saves", "integration_revision",
        "integration_target", "last_region", "last_stamp", "last_tool", "recent_captures",
        "recording_after", "recording_audio", "recording_clicks", "recording_draw_cursor",
        "recording_keys", "recording_camera", "camera_bubble_size", "camera_mirror",
        "recording_filename_pattern", "recording_folder",
        "recording_frame_rate", "remember_tool", "reuse_last_region",
        "save_folder", "setup_complete", "shortcut", "tool_defaults",
        "tray_toggles", "update_checked_on", "updating_to", "history_shortcut", "recents_style", "accent", "backdrop", "language",
        "text_shortcut", "measure_shortcut", "steps_shortcut", "draw_shortcut", "watermark_backing",
        "watermark_color", "watermark_font", "watermark_image",
        "watermark_kind", "watermark_text",
    )
    VALUES = (
        "null", "true", "0", "-1", "1.5", "NaN", "Infinity", "1" + "0" * 40,
        '""', '"\\u0000"', "[]", '["a"]', "[[]]", "[NaN, NaN, NaN, NaN]",
        "{}", '{"a": []}', '{"monitor": [], "spot": [[], []]}',
    )

    @staticmethod
    def _loaders():
        modules = [
            importlib.import_module(f"snipux.config.{found.name}")
            for found in pkgutil.iter_modules(config.__path__)
        ]
        return [
            function
            for module in modules
            for name, function in inspect.getmembers(module, inspect.isfunction)
            if name.startswith("load_") and function.__module__ == module.__name__
        ]

    @pytest.mark.parametrize("value", VALUES)
    def test_no_value_stops_a_setting_being_read(self, tmp_path, value):
        loaders = self._loaders()
        assert len(loaders) > 30
        for key in self.KEYS:
            (tmp_path / "config.json").write_text(f'{{"{key}": {value}}}')
            for load in loaders:
                load(config_dir=tmp_path)

    def test_a_setting_of_the_wrong_kind_is_its_default(self, tmp_path):
        (tmp_path / "config.json").write_text(
            '{"after_capture": [], "recording_after": {}, "recording_audio": ["mic"]}'
        )

        assert setup_desktop.load_after_capture(tmp_path) == tokens.AFTER_DEFAULT
        assert setup_desktop.load_recording_after(tmp_path) == tokens.RECORD_AFTER_DEFAULT
        assert setup_desktop.load_recording_audio(tmp_path) == tokens.AUDIO_DEFAULT
