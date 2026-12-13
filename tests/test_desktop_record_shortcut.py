"""Binding the record shortcut on Linux, and `--setup --record-shortcut`."""

import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from snipux import setup_desktop
from snipux.setup_desktop import gnome
from test_desktop_shortcuts import FakeGsettingsStore

pytestmark = pytest.mark.usefixtures("never_touch_the_real_desktop")


class TestBindLinuxRecordShortcut:
    """`bind_linux_shortcut(action=RECORD)`: what the platform seam calls."""

    @pytest.fixture(autouse=True)
    def _on_hyprland(self, tmp_path, monkeypatch, never_touch_the_real_desktop):
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Hyprland")
        monkeypatch.setenv("TMPDIR", "/tmp")
        monkeypatch.setattr(shutil, "which", lambda name: None)
        self.hypr = tmp_path / "hypr"
        self.hypr.mkdir()
        (self.hypr / "hyprland.lua").write_text("")
        self.config = tmp_path / "config"

    def _bind(self, shortcut=None):
        return setup_desktop.bind_linux_shortcut(
            Path("/opt/snipux"),
            shortcut,
            hypr_config_dir=self.hypr,
            action=setup_desktop.RECORD,
            config_dir=self.config,
        )

    def test_it_binds_the_remembered_shortcut(self):
        setup_desktop.save_record_shortcut("Control+Alt+V", self.config)

        message = self._bind()

        assert message.startswith("Bound Control+Alt+V")
        assert 'o.bind("CTRL + ALT + V", "Snipux record", ' in (
            self.hypr / "bindings.lua"
        ).read_text()

    def test_the_snip_shortcuts_key_is_refused_by_name(self):
        message = self._bind("Control+Alt+S")

        assert message == (
            "Control+Alt+S is already the Snipux shortcut. "
            "The record shortcut was not bound."
        )
        assert not (self.hypr / "bindings.lua").exists()

    def test_off_removes_what_was_bound(self):
        self._bind()
        assert "Snipux record" in (self.hypr / "bindings.lua").read_text()
        setup_desktop.save_record_shortcut(None, self.config)

        message = self._bind()

        assert "Removed the Snipux record shortcut" in message
        assert "Snipux record" not in (self.hypr / "bindings.lua").read_text()

    def test_unbinding_it_leaves_the_snip_bind(self):
        setup_desktop.bind_linux_shortcut(Path("/opt/snipux"), hypr_config_dir=self.hypr)
        self._bind()

        setup_desktop.unbind_linux_shortcut(
            hypr_config_dir=self.hypr, action=setup_desktop.RECORD
        )

        text = (self.hypr / "bindings.lua").read_text()
        assert '"Snipux snip"' in text
        assert '"Snipux record"' not in text

    def test_a_clash_takes_off_the_one_that_was_bound(self):
        # Left there, the old key would go on recording while Settings and
        # the report both say it is not bound.
        self._bind()

        message = self._bind("Control+Alt+S")

        assert "The record shortcut was not bound" in message
        assert "Snipux record" not in (self.hypr / "bindings.lua").read_text()

    def test_whether_it_is_set_is_read_from_the_file(self):
        def is_set():
            return setup_desktop.linux_shortcut_is_set(
                setup_desktop.RECORD, hypr_config_dir=self.hypr
            )

        assert not is_set()
        self._bind()
        assert is_set()


class _GsettingsWithBindings(FakeGsettingsStore):
    """`FakeGsettingsStore`, plus the `list-recursively` the conflict check
    runs over GNOME's own binding schemas. `listed` is what it prints.
    """

    def __init__(self, listed: str = ""):
        super().__init__()
        self.listed = listed

    def run(self, argv, **kwargs):
        if argv[1] == "list-recursively":
            self.calls.append(argv)
            return SimpleNamespace(stdout=self.listed)
        return super().run(argv, **kwargs)


class TestGnomeRecordShortcut:
    """The record shortcut's own custom-keybindings slot, beside the snip
    one's.
    """

    EXEC = Path("/opt/snipux/bin/snipux")
    RECORD_SCHEMA = (
        f"{gnome.MEDIA_KEYS_SCHEMA}.custom-keybinding:"
        f"{setup_desktop.RECORD.gnome_slot}"
    )

    @pytest.fixture
    def store(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gsettings")
        store = _GsettingsWithBindings()
        monkeypatch.setattr(subprocess, "run", store.run)
        return store

    def _keybindings(self, store) -> str:
        return store.values[(gnome.MEDIA_KEYS_SCHEMA, "custom-keybindings")]

    def test_the_two_slots_are_different_paths(self):
        assert setup_desktop.RECORD.gnome_slot != gnome.SLOT_PATH
        assert setup_desktop.RECORD.gnome_slot.endswith("/custom-keybindings/snipux-record/")

    def test_it_is_bound_in_a_slot_of_its_own(self, store):
        message = setup_desktop.bind_gnome_shortcut(self.EXEC, action=setup_desktop.RECORD)

        assert message == f"Bound Control+Alt+R to run: {self.EXEC} --record"
        assert store.values[(self.RECORD_SCHEMA, "command")] == f"{self.EXEC} --record"
        assert store.values[(self.RECORD_SCHEMA, "name")] == "snipux record"
        assert store.values[(self.RECORD_SCHEMA, "binding")] == gnome.to_gsettings(
            "Control+Alt+R"
        )

    def test_both_slots_are_listed_and_neither_overwrites_the_other(self, store):
        setup_desktop.bind_gnome_shortcut(self.EXEC)
        setup_desktop.bind_gnome_shortcut(self.EXEC, action=setup_desktop.RECORD)
        setup_desktop.bind_gnome_shortcut(self.EXEC, action=setup_desktop.RECORD)

        listed = self._keybindings(store)
        assert listed.count(f"'{gnome.SLOT_PATH}'") == 1
        assert listed.count(f"'{setup_desktop.RECORD.gnome_slot}'") == 1
        assert store.values[(gnome.SLOT_SCHEMA, "command")] == f"{self.EXEC} --snip"
        assert store.values[(self.RECORD_SCHEMA, "command")] == f"{self.EXEC} --record"

    def test_a_key_gnome_already_uses_is_refused_and_nothing_is_written(self, store):
        # GNOME takes a second owner for a key without a word and then
        # fires whichever it likes.
        store.listed = (
            "org.gnome.settings-daemon.plugins.media-keys screenreader ['<Alt><Control>r']\n"
        )

        message = setup_desktop.bind_gnome_shortcut(self.EXEC, action=setup_desktop.RECORD)

        assert message.startswith("Control+Alt+R is already ")
        assert "the record shortcut was not bound" in message
        assert not any(call[1] == "set" for call in store.calls)

    def test_a_key_another_custom_shortcut_uses_is_refused_by_its_name(self, store):
        other = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/custom0/"
        other_schema = f"{gnome.MEDIA_KEYS_SCHEMA}.custom-keybinding:{other}"
        store.values[(gnome.MEDIA_KEYS_SCHEMA, "custom-keybindings")] = f"['{other}']"
        store.values[(other_schema, "binding")] = "'<Primary><Alt>r'"
        store.values[(other_schema, "name")] = "'Run thing'"

        message = setup_desktop.bind_gnome_shortcut(self.EXEC, action=setup_desktop.RECORD)

        assert "Run thing" in message
        assert not any(call[1] == "set" for call in store.calls)

    def test_the_snip_slots_key_is_a_clash_like_any_other(self, store):
        setup_desktop.bind_gnome_shortcut(self.EXEC)
        writes = [call for call in store.calls if call[1] == "set"]

        message = setup_desktop.bind_gnome_shortcut(
            self.EXEC, "Control+Alt+S", action=setup_desktop.RECORD
        )

        assert "was not bound" in message
        assert [call for call in store.calls if call[1] == "set"] == writes

    def test_rebinding_it_to_the_key_it_already_has_is_not_a_clash(self, store):
        setup_desktop.bind_gnome_shortcut(self.EXEC, action=setup_desktop.RECORD)

        message = setup_desktop.bind_gnome_shortcut(self.EXEC, action=setup_desktop.RECORD)

        assert message.startswith("Bound Control+Alt+R")

    def test_the_snip_shortcut_is_still_bound_whatever_gnome_holds(self, store):
        # Unchanged on purpose: Settings' banner is that shortcut's warning.
        store.listed = (
            "org.gnome.settings-daemon.plugins.media-keys screenreader ['<Alt><Control>s']\n"
        )

        message = setup_desktop.bind_gnome_shortcut(self.EXEC)

        assert message.startswith("Bound Control+Alt+S")

    def test_removing_it_leaves_the_snip_slot(self, store):
        setup_desktop.bind_gnome_shortcut(self.EXEC)
        setup_desktop.bind_gnome_shortcut(self.EXEC, action=setup_desktop.RECORD)

        message = setup_desktop.unbind_gnome_shortcut(action=setup_desktop.RECORD)

        assert message == "Removed the Snipux record shortcut."
        assert self._keybindings(store) == f"['{gnome.SLOT_PATH}']"
        assert (self.RECORD_SCHEMA, "command") not in store.values
        assert store.values[(gnome.SLOT_SCHEMA, "command")] == f"{self.EXEC} --snip"

    def test_removing_the_snip_slot_leaves_it(self, store):
        setup_desktop.bind_gnome_shortcut(self.EXEC)
        setup_desktop.bind_gnome_shortcut(self.EXEC, action=setup_desktop.RECORD)

        setup_desktop.unbind_gnome_shortcut()

        assert self._keybindings(store) == f"['{setup_desktop.RECORD.gnome_slot}']"
        assert store.values[(self.RECORD_SCHEMA, "command")] == f"{self.EXEC} --record"

    def test_removing_one_that_was_never_set_says_so(self, store):
        message = setup_desktop.unbind_gnome_shortcut(action=setup_desktop.RECORD)

        assert message == "The Snipux record shortcut was not set -- nothing to remove."
        assert not any(call[1] == "set" for call in store.calls)

    def test_off_removes_the_slot(self, store):
        setup_desktop.bind_gnome_shortcut(self.EXEC, action=setup_desktop.RECORD)
        setup_desktop.save_record_shortcut(None)

        message = setup_desktop.bind_gnome_shortcut(self.EXEC, action=setup_desktop.RECORD)

        assert message == "Removed the Snipux record shortcut."
        assert self._keybindings(store) == "@as []"

    def test_the_two_can_swap_keys(self, store):
        setup_desktop.bind_gnome_shortcut(self.EXEC)
        setup_desktop.bind_gnome_shortcut(self.EXEC, action=setup_desktop.RECORD)

        setup_desktop.bind_gnome_shortcut(self.EXEC, "Control+Alt+R")
        setup_desktop.bind_gnome_shortcut(
            self.EXEC, "Control+Alt+S", action=setup_desktop.RECORD
        )

        assert store.values[(gnome.SLOT_SCHEMA, "binding")] == "<Control><Alt>r"
        assert store.values[(self.RECORD_SCHEMA, "binding")] == "<Control><Alt>s"

    def test_whether_it_is_set_is_asked_of_the_list(self, store):
        assert not setup_desktop.linux_shortcut_is_set(setup_desktop.RECORD)

        setup_desktop.bind_gnome_shortcut(self.EXEC, action=setup_desktop.RECORD)

        assert setup_desktop.linux_shortcut_is_set(setup_desktop.RECORD)
        assert not setup_desktop.linux_shortcut_is_set(setup_desktop.SNIP)


class TestRunSetupWithARecordShortcut:
    """`--setup` binds every shortcut; `--setup --record-shortcut` chooses
    the second, or turns it off. The others are off throughout, and have
    tests of their own.
    """

    @pytest.fixture(autouse=True)
    def _no_other_shortcut(self, tmp_path):
        setup_desktop.save_history_shortcut(None, tmp_path / "config")
        setup_desktop.save_text_shortcut(None, tmp_path / "config")
        setup_desktop.save_draw_shortcut(None, tmp_path / "config")

    @pytest.fixture
    def bound(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            gnome,
            "bind_gnome_shortcut",
            lambda exec_path, shortcut=None, action=setup_desktop.SNIP: calls.append(
                ("bind", action.name, shortcut)
            ) or "bound",
        )
        monkeypatch.setattr(
            gnome,
            "unbind_gnome_shortcut",
            lambda action=setup_desktop.SNIP: calls.append(("unbind", action.name)) or "unbound",
        )
        return calls

    @staticmethod
    def _setup(tmp_path, **kwargs):
        return setup_desktop.run_setup(
            exec_path=Path("/opt/snipux/bin/snipux"),
            applications_dir=tmp_path / "applications",
            autostart_dir=tmp_path / "autostart",
            hicolor_dir=tmp_path / "icons",
            config_dir=tmp_path / "config",
            **kwargs,
        )

    def test_the_one_given_is_bound_and_remembered(self, tmp_path, bound):
        assert self._setup(tmp_path, record_shortcut="Super+Shift+V") == 0

        assert bound == [
            ("bind", "snip", "Control+Alt+S"),
            ("bind", "record", "Super+Shift+V"),
        ]
        assert setup_desktop.load_record_shortcut(tmp_path / "config") == "Super+Shift+V"

    def test_a_later_setup_keeps_it(self, tmp_path, bound):
        self._setup(tmp_path, record_shortcut="Super+Shift+V")
        bound.clear()

        self._setup(tmp_path)

        assert ("bind", "record", "Super+Shift+V") in bound

    @pytest.mark.parametrize("word", ["off", "OFF", "none", ""])
    def test_off_unbinds_it_and_stays_off(self, tmp_path, bound, word):
        assert self._setup(tmp_path, record_shortcut=word) == 0

        assert bound == [("bind", "snip", "Control+Alt+S"), ("unbind", "record")]
        assert setup_desktop.load_record_shortcut(tmp_path / "config") is None

        bound.clear()
        self._setup(tmp_path)

        # Off, and a plain --setup has nothing to say about it.
        assert bound == [("bind", "snip", "Control+Alt+S")]

    def test_the_snip_shortcuts_key_is_refused_before_anything_is_written(
        self, tmp_path, bound, capsys
    ):
        assert self._setup(tmp_path, record_shortcut="Control+Alt+S") == 1

        assert "already the Snipux shortcut" in capsys.readouterr().err
        assert bound == []
        assert not (tmp_path / "applications").exists()
        assert setup_desktop.load_record_shortcut(tmp_path / "config") == "Control+Alt+R"

    def test_the_key_given_for_snipping_in_the_same_run_is_refused_too(
        self, tmp_path, bound, capsys
    ):
        exit_code = self._setup(
            tmp_path, shortcut="Super+Shift+X", record_shortcut="Super+Shift+X"
        )

        assert exit_code == 1
        assert "already the Snipux shortcut" in capsys.readouterr().err
        assert bound == []

    def test_one_that_is_not_a_shortcut_is_refused(self, tmp_path, bound, capsys):
        assert self._setup(tmp_path, record_shortcut="R") == 1

        assert capsys.readouterr().err.startswith("error: ")
        assert bound == []

    def test_a_snip_shortcut_on_its_default_key_leaves_it_unbound(self, tmp_path, bound):
        # Nothing was asked for by name, and the key is spoken for.
        assert self._setup(tmp_path, shortcut="Control+Alt+R") == 0

        assert bound == [("bind", "snip", "Control+Alt+R")]

    def test_remove_unbinds_all(self, tmp_path, bound):
        setup_desktop.run_remove(
            applications_dir=tmp_path / "applications",
            autostart_dir=tmp_path / "autostart",
            hicolor_dir=tmp_path / "icons",
            config_dir=tmp_path / "config",
        )

        assert bound == [("unbind", action.name) for action in setup_desktop.ACTIONS]

    def test_one_refused_leaves_the_other_unsaved_too(self, tmp_path, bound):
        assert self._setup(tmp_path, shortcut="Super+Shift+X", record_shortcut="R") == 1

        assert setup_desktop.load_shortcut(tmp_path / "config") == "Control+Alt+S"
        assert bound == []

    def test_one_turned_off_elsewhere_is_unbound_where_it_is_still_bound(
        self, tmp_path, bound, monkeypatch
    ):
        monkeypatch.setattr(
            setup_desktop.setup, "linux_shortcut_is_set", lambda action, **_kwargs: True
        )
        setup_desktop.save_record_shortcut(None, tmp_path / "config")

        self._setup(tmp_path)

        assert ("unbind", "record") in bound

    @pytest.mark.parametrize(
        "asked, said", [("Super+Shift+V", "will be bound now"), ("off", "is off now")]
    )
    def test_a_config_that_cannot_be_written_is_said(
        self, tmp_path, bound, monkeypatch, capsys, asked, said
    ):
        monkeypatch.setattr(
            setup_desktop.remember, "save_record_shortcut", lambda *_args: False
        )

        assert self._setup(tmp_path, record_shortcut=asked) == 0

        assert said in capsys.readouterr().err
        assert bound[-1] == (
            ("unbind", "record") if asked == "off" else ("bind", "record", asked)
        )

    def test_what_each_reported_is_passed_on(self, tmp_path, bound):
        reports = []

        self._setup(tmp_path, on_bound=lambda *said: reports.append(said))
        self._setup(
            tmp_path, record_shortcut="off", on_bound=lambda *said: reports.append(said)
        )

        assert reports == [
            ("bound", "bound", None, None, None, None, None, None),
            ("bound", None, None, None, None, None, None, None),
        ]


class TestAnUpgradeLeavesTheRecordShortcutToTheUser:
    def test_the_integration_revision_did_not_move_for_it(self):
        # A newer revision makes the next launch write something on its
        # own. The record shortcut is bound by saving Settings or running
        # --setup, never by an update. 5 moved it for KDE Plasma, where no
        # shortcut had ever been bound -- see `catch_up_kde`.
        assert setup_desktop.INTEGRATION_REVISION == 5
