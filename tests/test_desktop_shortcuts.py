"""Binding the snip shortcut on GNOME and on Hyprland."""

import posixpath
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from snipux import handoff, setup_desktop
from snipux.config import store
from snipux.setup_desktop import gnome, hyprconfig, hyprland

pytestmark = pytest.mark.usefixtures("never_touch_the_real_desktop")


class TestAppendSlot:
    SLOT = gnome.SLOT_PATH

    def test_appends_to_an_empty_list(self):
        assert gnome.append_slot("@as []") == f"['{self.SLOT}']"

    def test_appends_to_an_existing_populated_list(self):
        result = gnome.append_slot("['/existing/slot/']")

        assert result == f"['/existing/slot/', '{self.SLOT}']"

    def test_reuses_the_slot_if_already_present(self):
        current = f"['{self.SLOT}']"

        assert gnome.append_slot(current) == current


class FakeGsettingsStore:
    """A tiny in-memory stand-in for the real `gsettings` binary, keyed the
    same way real calls are: (schema, key) -> the string gsettings would
    have printed for `get`.
    """

    def __init__(self):
        self.values = {
            (gnome.MEDIA_KEYS_SCHEMA, "custom-keybindings"): "@as []"
        }
        self.calls = []

    def run(self, argv, **kwargs):
        self.calls.append(argv)
        if argv[1] == "get":
            schema, key = argv[2], argv[3]
            return SimpleNamespace(stdout=self.values.get((schema, key), "@as []"))
        if argv[1] == "set":
            schema, key, value = argv[2], argv[3], argv[4]
            self.values[(schema, key)] = value
            return SimpleNamespace(returncode=0)
        if argv[1] == "reset-recursively":
            schema = argv[2]
            for key in [key for key in self.values if key[0] == schema]:
                del self.values[key]
            return SimpleNamespace(returncode=0)
        raise AssertionError(f"unexpected gsettings invocation: {argv}")


class TestBindGnomeShortcut:
    def test_reports_a_note_when_gsettings_is_not_on_path(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: None)

        message = setup_desktop.bind_gnome_shortcut(Path("/opt/snipux/bin/snipux"))

        assert "gsettings not found" in message

    def test_binds_the_shortcut_to_the_given_exec_path(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gsettings")
        store = FakeGsettingsStore()
        monkeypatch.setattr(subprocess, "run", store.run)
        exec_path = Path("/opt/snipux/bin/snipux")

        message = setup_desktop.bind_gnome_shortcut(exec_path)

        assert f"Bound {setup_desktop.DEFAULT_SHORTCUT} to run: {exec_path} --snip" in message
        assert store.values[(gnome.SLOT_SCHEMA, "command")] == f"{exec_path} --snip"
        # GNOME is handed its own spelling, not the canonical readable one.
        assert store.values[(gnome.SLOT_SCHEMA, "binding")] == (
            setup_desktop.to_gsettings(setup_desktop.DEFAULT_SHORTCUT)
        )
        assert store.values[(gnome.SLOT_SCHEMA, "name")] == "snipux"

    def test_running_twice_leaves_the_slot_listed_exactly_once(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gsettings")
        store = FakeGsettingsStore()
        monkeypatch.setattr(subprocess, "run", store.run)
        exec_path = Path("/opt/snipux/bin/snipux")

        setup_desktop.bind_gnome_shortcut(exec_path)
        setup_desktop.bind_gnome_shortcut(exec_path)

        final_list = store.values[(gnome.MEDIA_KEYS_SCHEMA, "custom-keybindings")]
        assert final_list.count(gnome.SLOT_PATH) == 1

    def test_keeps_a_shortcut_the_user_already_configured(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gsettings")
        store = FakeGsettingsStore()
        store.values[(gnome.MEDIA_KEYS_SCHEMA, "custom-keybindings")] = (
            "['/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/custom0/']"
        )
        monkeypatch.setattr(subprocess, "run", store.run)

        setup_desktop.bind_gnome_shortcut(Path("/opt/snipux/bin/snipux"))

        final_list = store.values[(gnome.MEDIA_KEYS_SCHEMA, "custom-keybindings")]
        assert "custom0" in final_list
        assert gnome.SLOT_PATH in final_list

    def test_reports_a_note_when_reading_the_list_fails(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gsettings")

        def raising_run(argv, **kwargs):
            raise subprocess.CalledProcessError(1, argv)

        monkeypatch.setattr(subprocess, "run", raising_run)

        message = setup_desktop.bind_gnome_shortcut(Path("/opt/snipux/bin/snipux"))

        assert "could not read GNOME's custom-keybindings list" in message

    def test_reports_a_note_when_setting_the_shortcut_fails(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gsettings")

        def flaky_run(argv, **kwargs):
            if argv[1] == "get":
                return SimpleNamespace(stdout="@as []")
            raise subprocess.CalledProcessError(1, argv)

        monkeypatch.setattr(subprocess, "run", flaky_run)

        message = setup_desktop.bind_gnome_shortcut(Path("/opt/snipux/bin/snipux"))

        assert "setting the GNOME shortcut failed" in message


class TestRemoveSlot:
    SLOT = gnome.SLOT_PATH

    def test_returns_the_list_unchanged_when_the_slot_is_absent(self):
        current = "['/existing/slot/']"

        assert gnome.remove_slot(current) == current

    def test_removes_the_only_entry_down_to_an_empty_list(self):
        assert gnome.remove_slot(f"['{self.SLOT}']") == "@as []"

    def test_removes_the_slot_from_the_end_keeping_the_others(self):
        result = gnome.remove_slot(f"['/existing/slot/', '{self.SLOT}']")

        assert result == "['/existing/slot/']"

    def test_removes_the_slot_from_the_start_keeping_the_others(self):
        result = gnome.remove_slot(f"['{self.SLOT}', '/existing/slot/']")

        assert result == "['/existing/slot/']"

    def test_removes_the_slot_from_the_middle_keeping_the_others_in_order(self):
        result = gnome.remove_slot(
            f"['/a/', '{self.SLOT}', '/b/']"
        )

        assert result == "['/a/', '/b/']"


class TestUnbindGnomeShortcut:
    def test_reports_a_note_when_gsettings_is_not_on_path(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: None)

        message = setup_desktop.unbind_gnome_shortcut()

        assert "gsettings not found" in message
        assert "nothing to remove" in message.lower()

    def test_reports_plainly_when_the_shortcut_was_never_set(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gsettings")
        store = FakeGsettingsStore()
        monkeypatch.setattr(subprocess, "run", store.run)

        message = setup_desktop.unbind_gnome_shortcut()

        assert "was not set" in message
        assert "nothing to remove" in message.lower()
        # Nothing was written back -- there was nothing to change.
        assert not any(call[1] == "set" for call in store.calls)

    def test_removes_the_slot_and_reports_it(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gsettings")
        store = FakeGsettingsStore()
        store.values[(gnome.MEDIA_KEYS_SCHEMA, "custom-keybindings")] = (
            f"['{gnome.SLOT_PATH}']"
        )
        store.values[(gnome.SLOT_SCHEMA, "name")] = "snipux"
        monkeypatch.setattr(subprocess, "run", store.run)

        message = setup_desktop.unbind_gnome_shortcut()

        assert "Removed the Snipux shortcut" in message
        final_list = store.values[(gnome.MEDIA_KEYS_SCHEMA, "custom-keybindings")]
        assert gnome.SLOT_PATH not in final_list
        # reset-recursively cleared the slot's own keys.
        assert (gnome.SLOT_SCHEMA, "name") not in store.values

    def test_keeps_a_shortcut_the_user_configured_by_hand(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gsettings")
        store = FakeGsettingsStore()
        store.values[(gnome.MEDIA_KEYS_SCHEMA, "custom-keybindings")] = (
            f"['/existing/custom0/', '{gnome.SLOT_PATH}']"
        )
        monkeypatch.setattr(subprocess, "run", store.run)

        setup_desktop.unbind_gnome_shortcut()

        final_list = store.values[(gnome.MEDIA_KEYS_SCHEMA, "custom-keybindings")]
        assert "custom0" in final_list
        assert gnome.SLOT_PATH not in final_list

    def test_running_it_twice_is_harmless(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gsettings")
        store = FakeGsettingsStore()
        store.values[(gnome.MEDIA_KEYS_SCHEMA, "custom-keybindings")] = (
            f"['{gnome.SLOT_PATH}']"
        )
        monkeypatch.setattr(subprocess, "run", store.run)

        first = setup_desktop.unbind_gnome_shortcut()
        second = setup_desktop.unbind_gnome_shortcut()

        assert "Removed" in first
        assert "was not set" in second

    def test_reports_a_note_when_reading_the_list_fails(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gsettings")

        def raising_run(argv, **kwargs):
            raise subprocess.CalledProcessError(1, argv)

        monkeypatch.setattr(subprocess, "run", raising_run)

        message = setup_desktop.unbind_gnome_shortcut()

        assert "could not read GNOME's custom-keybindings list" in message

    def test_reports_a_note_when_removing_the_shortcut_fails(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gsettings")

        def flaky_run(argv, **kwargs):
            if argv[1] == "get":
                return SimpleNamespace(
                    stdout=f"['{gnome.SLOT_PATH}']"
                )
            raise subprocess.CalledProcessError(1, argv)

        monkeypatch.setattr(subprocess, "run", flaky_run)

        message = setup_desktop.unbind_gnome_shortcut()

        assert "removing the GNOME shortcut failed" in message


class TestHyprlandShortcut:
    @staticmethod
    def _run_ok():
        return Mock(return_value=SimpleNamespace(returncode=0, stdout="", stderr=""))

    def test_lua_setup_writes_a_delimited_block_and_backup(self, tmp_path, monkeypatch):
        monkeypatch.setenv("TMPDIR", "/tmp")
        monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/hyprctl")
        (tmp_path / "hyprland.lua").write_text('require("hypr.bindings")\n')
        bindings = tmp_path / "bindings.lua"
        bindings.write_text('o.bind("SUPER + B", "Browser", "chromium")\n')

        message = setup_desktop.bind_hyprland_shortcut(
            Path("/home/me/Applications/Snipux.AppImage"),
            "Control+Alt+S",
            config_dir=tmp_path,
            run=self._run_ok(),
        )

        text = bindings.read_text()
        assert hyprconfig.LUA_BEGIN in text
        assert 'o.bind("CTRL + ALT + S", "Snipux snip", ' in text
        # The fast path to the resident, then the full AppImage as fallback.
        resident = posixpath.join("/tmp", handoff.SERVER_NAME)
        assert f"nc -U {resident}" in text
        assert "exec /home/me/Applications/Snipux.AppImage --snip" in text
        assert 'o.bind("SUPER + B"' in text
        assert list(tmp_path.glob("bindings.lua.snipux.bak*"))
        assert "no config errors" in message

    def test_lua_setup_is_idempotent(self, tmp_path, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: None)
        (tmp_path / "hyprland.lua").write_text("")
        run = self._run_ok()

        setup_desktop.bind_hyprland_shortcut(
            Path("/opt/snipux"), config_dir=tmp_path, run=run
        )
        setup_desktop.bind_hyprland_shortcut(
            Path("/opt/snipux"), config_dir=tmp_path, run=run
        )

        text = (tmp_path / "bindings.lua").read_text()
        assert text.count(hyprconfig.LUA_BEGIN) == 1
        assert text.count('o.bind("CTRL + ALT + S"') == 1

    def test_existing_user_binding_is_reported_and_untouched(self, tmp_path):
        (tmp_path / "hyprland.lua").write_text("")
        bindings = tmp_path / "bindings.lua"
        original = 'o.bind("CTRL + ALT + S", "My snip", "other --snip")\n'
        bindings.write_text(original)

        message = setup_desktop.bind_hyprland_shortcut(
            Path("/opt/snipux"), config_dir=tmp_path, run=self._run_ok()
        )

        assert "already bound" in message
        assert bindings.read_text() == original
        assert list(tmp_path.glob("*.snipux.bak*")) == []

    def test_a_commented_out_binding_is_not_a_conflict(self, tmp_path, monkeypatch):
        # Omarchy's stock bindings.lua carries commented-out examples; they
        # were read as taken and the shortcut was refused over them.
        monkeypatch.setattr(shutil, "which", lambda name: None)
        (tmp_path / "hyprland.lua").write_text("")
        bindings = tmp_path / "bindings.lua"
        bindings.write_text(
            '-- o.bind("CTRL + ALT + S", "Example", "something")\n'
            '--[[\no.bind("CTRL + ALT + S", "Another", "something")\n]]\n'
        )

        message = setup_desktop.bind_hyprland_shortcut(
            Path("/opt/snipux"), config_dir=tmp_path, run=self._run_ok()
        )

        assert message.startswith("Bound ")
        assert bindings.read_text().count(hyprconfig.LUA_BEGIN) == 1

    def test_classic_config_uses_hyprland_conf_syntax(self, tmp_path, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: None)
        config = tmp_path / "hyprland.conf"
        config.write_text("$terminal = kitty\n")

        setup_desktop.bind_hyprland_shortcut(
            Path("/usr/bin/snipux"),
            "Super+Shift+X",
            config_dir=tmp_path,
            run=self._run_ok(),
        )

        line = next(
            l for l in config.read_text().splitlines() if l.startswith("bind = SHIFT SUPER, X")
        )
        assert "exec /usr/bin/snipux --snip" in line
        # hyprland.conf reads `$` as a variable, so the command must not have one.
        assert "$" not in line

    @pytest.mark.skipif(sys.platform == "win32", reason="runs /bin/sh stand-ins")
    def test_snip_command_writes_one_byte_to_the_resident_when_nc_works(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setenv("TMPDIR", str(tmp_path))
        nc_socket = handoff.SERVER_NAME
        record = tmp_path / "record"
        nc = tmp_path / "bin" / "nc"
        nc.parent.mkdir()
        nc.write_text(f'#!/bin/sh\necho "nc $*" >> {record}\ncat >> {record}\n')
        appimage = tmp_path / "Snipux.AppImage"
        appimage.write_text(f'#!/bin/sh\necho "appimage $*" >> {record}\n')
        nc.chmod(0o755)
        appimage.chmod(0o755)

        command = hyprland.shortcut_command(appimage)
        subprocess.run(
            command, shell=True, check=True, env={"PATH": f"{nc.parent}:/usr/bin:/bin"}
        )

        text = record.read_text()
        assert f"nc -U {nc_socket}" in text
        assert text.rstrip().endswith("S")  # the resident's snip request byte
        assert "appimage" not in text  # nothing was launched

    @pytest.mark.skipif(sys.platform == "win32", reason="runs /bin/sh stand-ins")
    def test_snip_command_falls_back_to_the_appimage_when_both_fail(self, tmp_path):
        record = tmp_path / "record"
        nc = tmp_path / "bin" / "nc"
        nc.parent.mkdir()
        nc.write_text("#!/bin/sh\nexit 1\n")  # no resident listening
        # Stood in for too, so the machine's own socat reaches nothing.
        socat = nc.parent / "socat"
        socat.write_text("#!/bin/sh\nexit 1\n")
        socat.chmod(0o755)
        appimage = tmp_path / "My Apps" / "Snipux.AppImage"
        appimage.parent.mkdir()
        appimage.write_text(f'#!/bin/sh\necho "appimage $*" >> {record}\n')
        nc.chmod(0o755)
        appimage.chmod(0o755)

        command = hyprland.shortcut_command(appimage)
        subprocess.run(
            command, shell=True, check=True, env={"PATH": f"{nc.parent}:/usr/bin:/bin"}
        )

        assert record.read_text() == "appimage --snip\n"

    @pytest.mark.skipif(sys.platform == "win32", reason="runs /bin/sh stand-ins")
    def test_snip_command_uses_socat_when_nc_is_not_installed(self, tmp_path):
        record = tmp_path / "record"
        tools = tmp_path / "bin"
        tools.mkdir()
        (tools / "sh").symlink_to(shutil.which("sh"))
        (tools / "cat").symlink_to(shutil.which("cat"))
        socat = tools / "socat"
        socat.write_text(f'#!/bin/sh\necho "socat $*" >> {record}\ncat >> {record}\n')
        socat.chmod(0o755)

        subprocess.run(
            hyprland.shortcut_command(tmp_path / "Snipux.AppImage"),
            shell=True, check=True, env={"PATH": str(tools)},
        )

        text = record.read_text()
        assert f"UNIX-CONNECT:{handoff.SERVER_NAME}" in text
        assert text.rstrip().endswith("S")

    @pytest.mark.skipif(sys.platform == "win32", reason="runs /bin/sh stand-ins")
    def test_snip_command_falls_back_when_neither_is_installed(self, tmp_path):
        record = tmp_path / "record"
        appimage = tmp_path / "Snipux.AppImage"
        appimage.write_text(f'#!/bin/sh\necho "appimage $*" >> {record}\n')
        appimage.chmod(0o755)
        # A PATH holding `sh` (the command is `sh -c ...`) and nothing else,
        # so `nc` cannot be found. printf is a shell builtin.
        only_sh = tmp_path / "only_sh"
        only_sh.mkdir()
        (only_sh / "sh").symlink_to(shutil.which("sh"))

        subprocess.run(
            hyprland.shortcut_command(appimage),
            shell=True, check=True, env={"PATH": str(only_sh)},
        )

        assert record.read_text() == "appimage --snip\n"

    def test_remove_deletes_only_its_marked_block_and_keeps_user_bindings(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(shutil, "which", lambda name: None)
        (tmp_path / "hyprland.lua").write_text("")
        bindings = tmp_path / "bindings.lua"
        bindings.write_text('o.bind("SUPER + B", "Browser", "chromium")\n')
        setup_desktop.bind_hyprland_shortcut(
            Path("/opt/snipux"), config_dir=tmp_path, run=self._run_ok()
        )

        message = setup_desktop.unbind_hyprland_shortcut(
            config_dir=tmp_path, run=self._run_ok()
        )

        text = bindings.read_text()
        assert "Browser" in text
        assert "snipux shortcut" not in text
        assert "Removed" in message

    def test_run_setup_dispatches_to_hyprland(self, tmp_path, monkeypatch):
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Hyprland")
        seen = []
        monkeypatch.setattr(
            hyprland,
            "bind_hyprland_shortcut",
            lambda path, shortcut=None, *, config_dir=None, action: seen.append(
                (path, shortcut, config_dir, action.name)
            ) or "bound",
        )

        setup_desktop.run_setup(
            exec_path=Path("/opt/snipux"),
            applications_dir=tmp_path / "applications",
            autostart_dir=tmp_path / "autostart",
            hicolor_dir=tmp_path / "icons",
            config_dir=tmp_path / "snipux-config",
            hypr_config_dir=tmp_path / "hypr",
        )

        assert seen == [
            (Path("/opt/snipux"), "Control+Alt+S", tmp_path / "hypr", "snip"),
            (Path("/opt/snipux"), "Control+Alt+R", tmp_path / "hypr", "record"),
            (Path("/opt/snipux"), "Control+Alt+H", tmp_path / "hypr", "history"),
            (Path("/opt/snipux"), "Control+Alt+C", tmp_path / "hypr", "text"),
            (Path("/opt/snipux"), "Control+Alt+D", tmp_path / "hypr", "draw"),
        ]
