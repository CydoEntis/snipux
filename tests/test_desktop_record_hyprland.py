"""Binding the record shortcut on Hyprland."""

import posixpath
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from snipux import handoff, setup_desktop
from snipux.setup_desktop import hyprland, omarchy

pytestmark = pytest.mark.usefixtures("never_touch_the_real_desktop")


class TestHyprlandRecordShortcut:
    """The record bind lives in a marked block of its own, beside the snip
    one, so writing or removing either leaves the other as it was.
    """

    APPIMAGE = Path("/home/me/Applications/Snipux.AppImage")
    RECORD_LINE = (
        'o.bind("CTRL + ALT + R", "Snipux record", "sh -c \'printf R | '
        f"nc -U {posixpath.join('/tmp', handoff.SERVER_NAME)} 2>/dev/null || "
        f"printf R | socat -u - UNIX-CONNECT:{posixpath.join('/tmp', handoff.SERVER_NAME)} "
        "2>/dev/null || "
        "exec /home/me/Applications/Snipux.AppImage --record'\")"
    )

    @staticmethod
    def _run_ok():
        return Mock(return_value=SimpleNamespace(returncode=0, stdout="", stderr=""))

    @pytest.fixture(autouse=True)
    def _a_lua_config(self, tmp_path, monkeypatch, never_touch_the_real_desktop):
        monkeypatch.setenv("TMPDIR", "/tmp")
        # No hyprctl: nothing here may reload a compositor.
        monkeypatch.setattr(shutil, "which", lambda name: None)
        self.hypr = tmp_path / "hypr"
        self.hypr.mkdir()
        (self.hypr / "hyprland.lua").write_text('require("hypr.bindings")\n')
        self.bindings = self.hypr / "bindings.lua"

    def _bind(self, action, shortcut=None, exec_path=None):
        return setup_desktop.bind_hyprland_shortcut(
            exec_path or self.APPIMAGE,
            shortcut,
            config_dir=self.hypr,
            run=self._run_ok(),
            action=action,
        )

    def _unbind(self, action):
        return setup_desktop.unbind_hyprland_shortcut(
            config_dir=self.hypr, run=self._run_ok(), action=action
        )

    def test_it_writes_exactly_the_documented_block(self):
        message = self._bind(setup_desktop.RECORD)

        assert self.bindings.read_text() == (
            "-- snipux record shortcut begin\n"
            f"{self.RECORD_LINE}\n"
            "-- snipux record shortcut end\n"
        )
        assert message.startswith("Bound Control+Alt+R to run: ")

    def test_both_blocks_live_side_by_side(self):
        self.bindings.write_text('o.bind("SUPER + B", "Browser", "chromium")\n')

        self._bind(setup_desktop.SNIP)
        self._bind(setup_desktop.RECORD)

        text = self.bindings.read_text()
        assert text.count("-- snipux shortcut begin\n") == 1
        assert text.count("-- snipux shortcut end\n") == 1
        assert text.count("-- snipux record shortcut begin\n") == 1
        assert text.count("-- snipux record shortcut end\n") == 1
        assert 'o.bind("CTRL + ALT + S", "Snipux snip", ' in text
        assert self.RECORD_LINE in text
        assert 'o.bind("SUPER + B", "Browser", "chromium")' in text

    def test_binding_either_twice_writes_each_once(self):
        for _ in range(2):
            self._bind(setup_desktop.SNIP)
            self._bind(setup_desktop.RECORD)

        text = self.bindings.read_text()
        assert text.count('"Snipux snip"') == 1
        assert text.count('"Snipux record"') == 1

    def test_rebinding_the_upper_block_to_the_same_key_rewrites_nothing(self):
        # A block is re-added at the end of the file, so without care a
        # no-op rebind of the first one swaps them: a write, a backup and
        # a compositor reload for no change.
        self._bind(setup_desktop.SNIP)
        self._bind(setup_desktop.RECORD)
        before = self.bindings.read_text()
        backups = sorted(self.hypr.glob("*.snipux.bak*"))

        message = self._bind(setup_desktop.SNIP)

        assert "already bound by Snipux" in message
        assert self.bindings.read_text() == before
        assert sorted(self.hypr.glob("*.snipux.bak*")) == backups

    def test_removing_the_record_block_leaves_the_snip_block(self):
        self._bind(setup_desktop.SNIP)
        snip_only = self.bindings.read_text()
        self._bind(setup_desktop.RECORD)

        message = self._unbind(setup_desktop.RECORD)

        assert self.bindings.read_text() == snip_only
        assert "Removed the Snipux record shortcut" in message

    def test_removing_the_snip_block_leaves_the_record_block(self):
        self._bind(setup_desktop.RECORD)
        record_only = self.bindings.read_text()
        self._bind(setup_desktop.SNIP)

        message = self._unbind(setup_desktop.SNIP)

        assert self.bindings.read_text() == record_only
        assert "Removed the Snipux shortcut" in message

    def test_removing_one_that_was_never_set_says_so_and_writes_nothing(self):
        self._bind(setup_desktop.SNIP)
        before = self.bindings.read_text()

        message = self._unbind(setup_desktop.RECORD)

        assert "record shortcut was not set" in message
        assert self.bindings.read_text() == before

    def test_changing_the_record_key_replaces_its_block_only(self):
        self._bind(setup_desktop.SNIP)
        self._bind(setup_desktop.RECORD)

        self._bind(setup_desktop.RECORD, "Super+Shift+V")

        text = self.bindings.read_text()
        assert text.count('"Snipux record"') == 1
        assert 'o.bind("SHIFT + SUPER + V", "Snipux record", ' in text
        assert 'o.bind("CTRL + ALT + S", "Snipux snip", ' in text

    def test_a_record_shortcut_that_is_off_removes_its_block(self):
        self._bind(setup_desktop.SNIP)
        snip_only = self.bindings.read_text()
        self._bind(setup_desktop.RECORD)
        setup_desktop.save_record_shortcut(None)

        self._bind(setup_desktop.RECORD)

        assert self.bindings.read_text() == snip_only

    def test_it_will_not_take_the_snip_blocks_key(self):
        self._bind(setup_desktop.SNIP)
        before = self.bindings.read_text()

        message = self._bind(setup_desktop.RECORD, "Control+Alt+S")

        assert "already bound" in message
        assert self.bindings.read_text() == before

    def test_it_will_not_take_a_key_the_user_bound_themselves(self):
        original = 'o.bind("CTRL + ALT + R", "Reload waybar", "waybar-reload")\n'
        self.bindings.write_text(original)

        message = self._bind(setup_desktop.RECORD)

        assert "already bound" in message
        assert self.bindings.read_text() == original
        assert list(self.hypr.glob("*.snipux.bak*")) == []

    def test_hyprlands_own_bind_call_counts_as_taken_too(self):
        original = 'hl.bind("CTRL + ALT + R", hl.dsp.exec_cmd("something"))\n'
        self.bindings.write_text(original)

        assert "already bound" in self._bind(setup_desktop.RECORD)
        assert self.bindings.read_text() == original

    def _omarchy_defaults(self, monkeypatch, tmp_path, text):
        defaults = tmp_path / "omarchy-bindings"
        defaults.mkdir()
        (defaults / "utilities.lua").write_text(text)
        monkeypatch.setattr(omarchy, "DEFAULT_BINDINGS_DIR", defaults)
        return defaults

    def test_a_key_one_of_omarchys_defaults_holds_is_refused(self, monkeypatch, tmp_path):
        # Omarchy's own binds are loaded ahead of the user's bindings.lua
        # and are not in it, so the file alone would call the key free.
        self._omarchy_defaults(
            monkeypatch, tmp_path, 'o.bind("CTRL + ALT + R", "Something", "omarchy-thing")\n'
        )
        self.bindings.write_text('o.bind("SUPER + B", "Browser", "chromium")\n')
        before = self.bindings.read_text()

        message = self._bind(setup_desktop.RECORD)

        assert "already one of Omarchy's own bindings" in message
        assert "Snipux left it unchanged" in message
        assert self.bindings.read_text() == before
        assert list(self.hypr.glob("*.snipux.bak*")) == []

    def test_an_omarchy_default_under_another_spelling_is_still_found(
        self, monkeypatch, tmp_path
    ):
        self._omarchy_defaults(
            monkeypatch, tmp_path, 'o.bind("ALT + CTRL + r", "Something", "omarchy-thing")\n'
        )

        assert "Omarchy's own bindings" in self._bind(setup_desktop.RECORD)
        assert not self.bindings.exists()

    def test_an_omarchy_default_the_user_unbound_is_free_again(self, monkeypatch, tmp_path):
        # `hl.unbind` in the user's own file is how Omarchy says a default
        # is to be replaced.
        self._omarchy_defaults(
            monkeypatch, tmp_path, 'o.bind("CTRL + ALT + R", "Something", "omarchy-thing")\n'
        )
        self.bindings.write_text('hl.unbind("CTRL + ALT + R")\n')

        message = self._bind(setup_desktop.RECORD)

        assert message.startswith("Bound Control+Alt+R")
        text = self.bindings.read_text()
        assert 'hl.unbind("CTRL + ALT + R")' in text
        assert self.RECORD_LINE in text

    def test_a_commented_out_unbind_releases_nothing(self, monkeypatch, tmp_path):
        self._omarchy_defaults(
            monkeypatch, tmp_path, 'o.bind("CTRL + ALT + R", "Something", "omarchy-thing")\n'
        )
        self.bindings.write_text('-- hl.unbind("CTRL + ALT + R")\n')

        assert "Omarchy's own bindings" in self._bind(setup_desktop.RECORD)

    def test_a_commented_out_omarchy_default_is_not_a_clash(self, monkeypatch, tmp_path):
        self._omarchy_defaults(
            monkeypatch, tmp_path, '-- o.bind("CTRL + ALT + R", "Example", "omarchy-thing")\n'
        )

        assert self._bind(setup_desktop.RECORD).startswith("Bound ")

    def test_the_snip_shortcut_is_checked_against_omarchys_defaults_too(
        self, monkeypatch, tmp_path
    ):
        self._omarchy_defaults(
            monkeypatch, tmp_path, 'o.bind("CTRL + ALT + S", "Something", "omarchy-thing")\n'
        )

        assert "Omarchy's own bindings" in self._bind(setup_desktop.SNIP)
        assert not self.bindings.exists()

    def test_no_omarchy_on_this_machine_is_not_an_error(self, monkeypatch, tmp_path):
        monkeypatch.setattr(omarchy, "DEFAULT_BINDINGS_DIR", tmp_path / "not-there")

        assert self._bind(setup_desktop.RECORD).startswith("Bound ")

    def test_settings_is_told_where_a_key_is_taken(self, monkeypatch, tmp_path):
        self.bindings.write_text('o.bind("SUPER + B", "Browser", "chromium")\n')
        self._bind(setup_desktop.SNIP)
        self._bind(setup_desktop.RECORD)
        self._omarchy_defaults(
            monkeypatch, tmp_path, 'o.bind("SUPER + SHIFT + V", "Paste", "omarchy-paste")\n'
        )

        def conflict(shortcut):
            return setup_desktop.find_hyprland_conflict(shortcut, config_dir=self.hypr)

        # Neither of Snipux's own blocks: the window compares the two
        # shortcuts it holds, and the file is what they are about to replace.
        assert conflict("Control+Alt+R") is None
        assert conflict("Control+Alt+S") is None
        assert conflict("Super+B") == f"bound in {self.bindings}"
        assert conflict("Super+Shift+V") == "one of Omarchy's own bindings"
        assert conflict("Control+Alt+K") is None

    def test_a_bindings_file_that_is_not_text_is_left_alone(self):
        self.bindings.write_bytes(b"\xff\xfe not utf-8")

        assert setup_desktop.find_hyprland_conflict("Super+B", config_dir=self.hypr) is None
        assert self._bind(setup_desktop.RECORD).startswith("Note: could not read")
        assert self._unbind(setup_desktop.RECORD).startswith("Note: could not remove")
        assert self.bindings.read_bytes() == b"\xff\xfe not utf-8"

    def test_the_two_can_swap_keys(self):
        self._bind(setup_desktop.SNIP)
        self._bind(setup_desktop.RECORD)

        assert self._bind(setup_desktop.SNIP, "Control+Alt+R").startswith("Bound ")
        assert self._bind(setup_desktop.RECORD, "Control+Alt+S").startswith("Bound ")

        text = self.bindings.read_text()
        assert text.count("snipux shortcut begin") == 1
        assert text.count("snipux record shortcut begin") == 1
        assert 'o.bind("CTRL + ALT + R", "Snipux snip", ' in text
        assert 'o.bind("CTRL + ALT + S", "Snipux record", ' in text

    def test_the_classic_config_gets_its_own_block_too(self, tmp_path):
        classic = tmp_path / "classic"
        classic.mkdir()
        config = classic / "hyprland.conf"
        config.write_text("$terminal = kitty\n")
        for action in (setup_desktop.SNIP, setup_desktop.RECORD):
            setup_desktop.bind_hyprland_shortcut(
                Path("/usr/bin/snipux"), config_dir=classic, run=self._run_ok(), action=action
            )

        text = config.read_text()
        assert "# snipux shortcut begin\n" in text
        assert "# snipux record shortcut begin\n" in text
        record = next(l for l in text.splitlines() if l.startswith("bind = CTRL ALT, R"))
        assert "exec /usr/bin/snipux --record" in record
        assert "$" not in record

        setup_desktop.unbind_hyprland_shortcut(
            config_dir=classic, run=self._run_ok(), action=setup_desktop.RECORD
        )

        text = config.read_text()
        assert "snipux record shortcut" not in text
        assert "# snipux shortcut begin\n" in text
        assert "$terminal = kitty" in text

    @pytest.mark.skipif(sys.platform == "win32", reason="runs /bin/sh stand-ins")
    def test_the_command_sends_the_record_byte_to_the_resident(self, tmp_path, monkeypatch):
        monkeypatch.setenv("TMPDIR", str(tmp_path))
        said = tmp_path / "said"
        nc = tmp_path / "bin" / "nc"
        nc.parent.mkdir()
        nc.write_text(f'#!/bin/sh\necho "nc $*" >> {said}\ncat >> {said}\n')
        appimage = tmp_path / "Snipux.AppImage"
        appimage.write_text(f'#!/bin/sh\necho "appimage $*" >> {said}\n')
        nc.chmod(0o755)
        appimage.chmod(0o755)

        command = hyprland.shortcut_command(appimage, setup_desktop.RECORD)
        subprocess.run(
            command, shell=True, check=True, env={"PATH": f"{nc.parent}:/usr/bin:/bin"}
        )

        text = said.read_text()
        assert f"nc -U {posixpath.join(tmp_path.as_posix(), handoff.SERVER_NAME)}" in text
        assert text.rstrip().endswith("R")
        assert "appimage" not in text

    @pytest.mark.skipif(sys.platform == "win32", reason="runs /bin/sh stand-ins")
    def test_the_command_falls_back_to_record_on_the_appimage(self, tmp_path):
        said = tmp_path / "said"
        nc = tmp_path / "bin" / "nc"
        nc.parent.mkdir()
        nc.write_text("#!/bin/sh\nexit 1\n")
        # Else a real socat in /usr/bin reaches a snipux running on this machine.
        socat = nc.parent / "socat"
        socat.write_text("#!/bin/sh\nexit 1\n")
        appimage = tmp_path / "Snipux.AppImage"
        appimage.write_text(f'#!/bin/sh\necho "appimage $*" >> {said}\n')
        nc.chmod(0o755)
        socat.chmod(0o755)
        appimage.chmod(0o755)

        subprocess.run(
            hyprland.shortcut_command(appimage, setup_desktop.RECORD),
            shell=True, check=True, env={"PATH": f"{nc.parent}:/usr/bin:/bin"},
        )

        assert said.read_text() == "appimage --record\n"

    @pytest.mark.parametrize("bind", ["bind", "bindd", "bindel"])
    def test_every_spelling_of_bind_in_the_classic_config_is_taken(self, tmp_path, bind):
        classic = tmp_path / "classic"
        classic.mkdir()
        config = classic / "hyprland.conf"
        original = f"{bind} = CTRL ALT, R, exec, something\n"
        config.write_text(original)

        message = setup_desktop.bind_hyprland_shortcut(
            self.APPIMAGE, config_dir=classic, run=self._run_ok(), action=setup_desktop.RECORD
        )

        assert "already bound" in message
        assert config.read_text() == original


class TestHyprlandPrintScreen:
    """Print Screen with nothing held, in both of Hyprland's languages."""

    APPIMAGE = Path("/home/me/Applications/Snipux.AppImage")

    @pytest.fixture(autouse=True)
    def _a_config(self, tmp_path, monkeypatch, never_touch_the_real_desktop):
        monkeypatch.setattr(shutil, "which", lambda name: None)
        monkeypatch.setattr(omarchy, "DEFAULT_BINDINGS_DIR", tmp_path / "defaults")
        self.hypr = tmp_path / "hypr"
        self.hypr.mkdir()

    def _bind(self, shortcut="Print"):
        return setup_desktop.bind_hyprland_shortcut(
            self.APPIMAGE, shortcut, config_dir=self.hypr, run=Mock()
        )

    def test_a_lua_config_binds_the_key_alone(self):
        (self.hypr / "hyprland.lua").write_text("")

        self._bind()

        assert 'o.bind("PRINT", "Snipux snip", ' in (self.hypr / "bindings.lua").read_text()

    def test_a_conf_binds_it_with_an_empty_modifier_field(self):
        (self.hypr / "hyprland.conf").write_text("")

        self._bind()

        assert "\nbind = , PRINT, exec, " in (self.hypr / "hyprland.conf").read_text()

    def test_a_conf_that_already_binds_it_is_left_alone(self):
        mine = "bind = , Print, exec, grimblast copy area\n"
        (self.hypr / "hyprland.conf").write_text(mine)

        message = self._bind()

        assert "Print is already bound in" in message
        assert (self.hypr / "hyprland.conf").read_text() == mine

    def test_omarchys_own_print_screen_is_named(self, tmp_path):
        (self.hypr / "hyprland.lua").write_text("")
        (tmp_path / "defaults").mkdir()
        (tmp_path / "defaults" / "utilities.lua").write_text(
            'o.bind("PRINT", "Screenshot", "omarchy-capture-screenshot")\n'
        )

        assert setup_desktop.find_hyprland_conflict("Print", config_dir=self.hypr) == (
            "one of Omarchy's own bindings"
        )
        assert "Print is already one of Omarchy's own bindings" in self._bind()
        # With a modifier it is another combination.
        assert setup_desktop.find_hyprland_conflict("Shift+Print", config_dir=self.hypr) is None
