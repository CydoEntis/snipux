"""The clothesline's shortcut: kept, bound beside the other two, and pressed."""

import ctypes
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QMessageBox

from app_support import (
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    make_controller,
    make_transport_state,
    qapp,
)
from snipux import platform, setup_desktop
from snipux.app import first_launch
from snipux.capture import BackendRegistry
from snipux.platform import windows
from snipux.platform.windows import hotkey
from snipux.settings import SettingsWindow
from snipux.setup_desktop import gnome
from test_desktop_record_shortcut import _GsettingsWithBindings
from test_platform_windows_hotkey import FakeUser32Hotkey, patch_windows_hotkey_dll

HISTORY = setup_desktop.HISTORY
RECORD = setup_desktop.RECORD
SNIP = setup_desktop.SNIP
EXEC = Path("/opt/snipux/bin/snipux")


class TestWhatIsKept:
    def test_it_is_ctrl_alt_h_until_said_otherwise(self, tmp_path):
        assert setup_desktop.load_history_shortcut(tmp_path) == "Control+Alt+H"

    def test_off_stays_off(self, tmp_path):
        setup_desktop.save_history_shortcut(None, tmp_path)

        assert setup_desktop.load_history_shortcut(tmp_path) is None

    @pytest.mark.parametrize("save", ["save_shortcut", "save_record_shortcut"])
    def test_a_key_already_given_to_another_shortcut_keeps_its_meaning(self, tmp_path, save):
        getattr(setup_desktop, save)("Control+Alt+H", tmp_path)

        assert setup_desktop.load_history_shortcut(tmp_path) is None

    @pytest.mark.parametrize("taken", ["Control+Alt+S", "Control+Alt+R"])
    def test_setup_refuses_another_shortcuts_key(self, tmp_path, capsys, taken):
        remembered = setup_desktop.remember_shortcuts(
            None, None, tmp_path, history_shortcut=taken
        )

        assert not remembered
        assert "already the Snipux" in capsys.readouterr().err
        assert setup_desktop.load_history_shortcut(tmp_path) == "Control+Alt+H"

    def test_setup_lets_it_have_the_key_of_one_turned_off_in_the_same_run(self, tmp_path):
        assert setup_desktop.remember_shortcuts(
            None, "off", tmp_path, history_shortcut="Control+Alt+R"
        )

        assert setup_desktop.load_history_shortcut(tmp_path) == "Control+Alt+R"


class TestOnGnome:
    @pytest.fixture
    def store(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gsettings")
        store = _GsettingsWithBindings()
        monkeypatch.setattr(subprocess, "run", store.run)
        return store

    def test_it_is_bound_in_a_slot_of_its_own(self, store):
        message = setup_desktop.bind_gnome_shortcut(EXEC, action=HISTORY)

        schema = f"{gnome.MEDIA_KEYS_SCHEMA}.custom-keybinding:{HISTORY.gnome_slot}"
        assert message == f"Bound Control+Alt+H to run: {EXEC} --history"
        assert store.values[(schema, "command")] == f"{EXEC} --history"

    def test_a_key_gnome_already_uses_is_refused(self, store):
        store.listed = (
            "org.gnome.settings-daemon.plugins.media-keys screenreader ['<Alt><Control>h']\n"
        )

        message = setup_desktop.bind_gnome_shortcut(EXEC, action=HISTORY)

        assert "the recents shortcut was not bound" in message
        assert not any(call[1] == "set" for call in store.calls)

    def test_the_record_shortcut_ignores_only_the_slots_bound_after_it(self, monkeypatch, store):
        asked = []
        monkeypatch.setattr(
            gnome,
            "find_shortcut_conflicts_named",
            lambda shortcut, ignoring: asked.append(ignoring) or [],
        )

        for action in (RECORD, HISTORY):
            setup_desktop.bind_gnome_shortcut(EXEC, "Control+Alt+K", action=action)

        tools = tuple(tool.gnome_slot for tool in setup_desktop.TOOLS)
        assert asked == [
            (RECORD.gnome_slot, HISTORY.gnome_slot, *tools), (HISTORY.gnome_slot, *tools)
        ]


class TestOnHyprland:
    @pytest.fixture(autouse=True)
    def _a_lua_config(self, tmp_path, monkeypatch):
        # No hyprctl: nothing here may reload a compositor.
        monkeypatch.setattr(shutil, "which", lambda name: None)
        self.hypr = tmp_path
        (tmp_path / "hyprland.lua").write_text("")

    def _bind(self, action, shortcut):
        run = Mock(return_value=SimpleNamespace(returncode=0, stdout="", stderr=""))
        return setup_desktop.bind_hyprland_shortcut(
            EXEC, shortcut, config_dir=self.hypr, run=run, action=action
        )

    def test_it_has_a_block_beside_the_others(self):
        for action, key in ((SNIP, "S"), (RECORD, "R"), (HISTORY, "H")):
            assert self._bind(action, f"Control+Alt+{key}").startswith("Bound ")

        text = (self.hypr / "bindings.lua").read_text()
        assert text.count(" begin\n") == 3
        assert "printf H" in text and "--history" in text

    def test_it_and_the_record_shortcut_can_swap_keys(self):
        self._bind(RECORD, "Control+Alt+R")
        self._bind(HISTORY, "Control+Alt+H")

        assert self._bind(RECORD, "Control+Alt+H").startswith("Bound ")
        assert self._bind(HISTORY, "Control+Alt+R").startswith("Bound ")

    def test_it_does_not_take_the_record_shortcuts_key(self):
        self._bind(RECORD, "Control+Alt+R")

        assert "Snipux left it unchanged" in self._bind(HISTORY, "Control+Alt+R")


class TestOnWindows:
    @pytest.fixture
    def user32(self, monkeypatch):
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)
        return user32

    def test_all_three_are_held_at_once(self, user32):
        current = windows.WindowsPlatform()

        current.bind_shortcut()
        current.bind_record_shortcut()

        assert current.bind_history_shortcut() == "Bound Control+Alt+H to show your recents."
        assert [(id_, vk) for id_, _mod, vk in user32.registered] == [
            (hotkey.SNIP_HOTKEY_ID, ord("S")),
            (hotkey.RECORD_HOTKEY_ID, ord("R")),
            (hotkey.HISTORY_HOTKEY_ID, ord("H")),
        ]

    def test_the_record_shortcut_takes_its_key_when_they_swap(self, user32):
        current = windows.WindowsPlatform()
        current.bind_record_shortcut()
        current.bind_history_shortcut()

        current.bind_record_shortcut("Control+Alt+H")

        assert user32.unregistered == [hotkey.HISTORY_HOTKEY_ID, hotkey.RECORD_HOTKEY_ID]
        assert not current.holds_history_shortcut()

    def test_off_releases_it(self, user32):
        current = windows.WindowsPlatform()
        current.bind_history_shortcut()
        setup_desktop.save_history_shortcut(None)

        assert current.bind_history_shortcut() == "The recents shortcut is off."
        assert user32.unregistered == [hotkey.HISTORY_HOTKEY_ID]

    def test_its_press_is_told_from_the_others(self):
        pressed = []
        heard = hotkey.HotkeyEventFilter(
            lambda: pressed.append("snip"),
            lambda: pressed.append("record"),
            lambda: pressed.append("history"),
        )

        for id_ in (hotkey.HISTORY_HOTKEY_ID, hotkey.RECORD_HOTKEY_ID, hotkey.SNIP_HOTKEY_ID):
            message = hotkey._MSG(message=hotkey._WM_HOTKEY, wParam=id_)
            heard.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(message))

        assert pressed == ["history", "record", "snip"]


class TestPressingIt:
    @pytest.fixture
    def controller(self, make_controller):
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )
        yield controller
        controller.history.close()

    def test_the_first_press_opens_the_clothesline_and_the_second_closes_it(self, controller):
        controller.toggle_history()
        overlay = controller.history.overlay
        assert overlay.isVisible()

        controller.toggle_history()
        assert not overlay.isVisible()

        controller.toggle_history()
        assert controller.history.overlay.isVisible()

    def test_it_does_nothing_over_a_snip_being_taken(self, controller):
        controller.overlay.window = SimpleNamespace(isVisible=lambda: True)

        controller.toggle_history()

        controller.overlay.window = None
        assert controller.history.overlay is None


class TestWhatTheFirstLaunchSays:
    @pytest.fixture
    def said(self, monkeypatch):
        for name in ("shortcut", "record_shortcut", "history_shortcut"):
            monkeypatch.setattr(platform.current, f"{name}_problem", None, raising=False)
        said = []
        self.announce = lambda: first_launch._announce(said.append)
        return said

    def test_all_of_them(self, said):
        self.announce()

        assert (
            "Control+Alt+S starts a snip, Control+Alt+R a recording, "
            "Control+Alt+H shows your recents and Control+Alt+C copies text."
        ) in said[0]

    def test_one_that_could_not_be_bound_is_named(self, said, monkeypatch):
        monkeypatch.setattr(platform.current, "history_shortcut_problem", "It is taken.")

        self.announce()

        assert "shows your recents" not in said[0]
        assert said[0].endswith("Its recents shortcut is not bound: It is taken.")


@pytest.mark.usefixtures("gnome_conflict_check")
class TestInSettings:
    @pytest.fixture(autouse=True)
    def _gnome_holds_nothing(self, monkeypatch):
        monkeypatch.setattr(
            setup_desktop, "find_shortcut_conflicts_named", lambda shortcut: []
        )

    def test_clear_then_save_turns_it_off(self, tmp_path):
        window = SettingsWindow(config_dir=tmp_path)

        window.capture_pane.history_recorder._clear.click()
        window._save()

        assert setup_desktop.load_history_shortcut(tmp_path) is None
        assert "still open from the tray" in window.capture_pane._history_conflict.text()

    @pytest.mark.parametrize("taken", ["Control+Alt+S", "Control+Alt+R"])
    def test_save_refuses_another_shortcuts_key(self, tmp_path, monkeypatch, taken):
        warnings = []
        monkeypatch.setattr(
            QMessageBox, "warning", lambda parent, title, text: warnings.append(text)
        )
        window = SettingsWindow(config_dir=tmp_path)
        window.capture_pane.history_recorder.set_shortcut(taken)

        window._save()

        assert len(warnings) == 1 and "showing recents" in warnings[0]
        assert setup_desktop.load_history_shortcut(tmp_path) == "Control+Alt+H"
