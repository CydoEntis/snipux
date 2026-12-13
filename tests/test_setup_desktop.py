"""SNX-73: `snipux --setup` -- the desktop entry, autostart entry, and
GNOME shortcut a pip/pipx install of the wheel cannot set up on its own.

No test here touches the real `~/.local/share`, `~/.config`, or `gsettings`
-- but that is enforced by conftest's `never_touch_the_real_desktop`, not by
each test remembering to. It was a claim in this docstring long before it
was true: every directory has to be passed in explicitly, and the two that
are easiest to forget -- `config_dir` and the GNOME shortcut -- have no
argument at most call sites at all, so omitting them silently wrote to the
developer's own machine. `run_setup(exec_path=Path("/opt/snipux/bin/snipux"))`
reads as a fixture and is in fact a write: it pointed a real keybinding at a
path that does not exist, and the shortcut then did nothing until the next
install.sh put it back.
"""

import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath
from unittest.mock import Mock

import pytest

from conftest import REAL_HOME
from snipux import setup_desktop
from snipux.design import PACKAGE_DIR, tokens
from snipux.setup_desktop import gnome, hyprconfig, hyprland, icons

pytestmark = pytest.mark.usefixtures("never_touch_the_real_desktop")


class TestFindConsoleScript:
    def test_a_frozen_bundle_is_its_own_console_script(self, tmp_path, monkeypatch):
        # SNX-96: a PyInstaller build sets sys.frozen and sys.executable to
        # its own .exe, which has no separate pip-generated wrapper beside
        # it -- and the machine it targets may have no other Python for
        # shutil.which to fall back to. That combination must resolve to
        # the running executable itself, not fall through to either guess
        # below (both of which this test leaves pointing at nothing, so a
        # regression back to the old order would fail loudly).
        exe = tmp_path / "snipux.exe"
        exe.write_text("")
        monkeypatch.setattr(sys, "executable", str(exe))
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(shutil, "which", lambda name: None)

        found = setup_desktop.find_console_script()

        assert found == exe.resolve()

    def test_an_appimage_names_the_file_rather_than_its_mount(self, tmp_path, monkeypatch):
        # An AppImage is frozen too, but its sys.executable lives inside the
        # squashfs AppRun mounts for that one run, under a /tmp path with a
        # fresh random suffix every launch and no existence in between. The
        # .desktop entry and the GNOME shortcut written from it both outlive
        # the process, so what they must name is the .AppImage file the user
        # keeps -- which AppRun exports as $APPIMAGE.
        mount = tmp_path / ".mount_snipuxAbCdEf" / "usr" / "bin"
        mount.mkdir(parents=True)
        inside_the_mount = mount / "snipux"
        inside_the_mount.write_text("")
        appimage = tmp_path / "Snipux-1.0.0-x86_64.AppImage"
        appimage.write_text("")
        monkeypatch.setattr(sys, "executable", str(inside_the_mount))
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setenv("APPIMAGE", str(appimage))

        found = setup_desktop.find_console_script()

        assert found == appimage.resolve()

    def test_an_appimage_variable_naming_nothing_falls_back(self, tmp_path, monkeypatch):
        # $APPIMAGE inherited from some other process, or naming a file
        # since deleted or moved, must lose to the bundle that is
        # demonstrably running: an entry pointing at a file that is not
        # there is worse than one pointing at a mount that at least exists
        # while it is being written.
        exe = tmp_path / "snipux"
        exe.write_text("")
        monkeypatch.setattr(sys, "executable", str(exe))
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setenv("APPIMAGE", str(tmp_path / "moved-away.AppImage"))
        monkeypatch.setattr(shutil, "which", lambda name: None)

        found = setup_desktop.find_console_script()

        assert found == exe.resolve()

    def test_prefers_the_script_next_to_sys_executable(self, tmp_path, monkeypatch):
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        python = bin_dir / "python"
        python.write_text("")
        script = bin_dir / "snipux"
        script.write_text("")
        monkeypatch.setattr(sys, "executable", str(python))

        found = setup_desktop.find_console_script()

        assert found == script.resolve()

    def test_falls_back_to_shutil_which_when_no_sibling_script_exists(
        self, tmp_path, monkeypatch
    ):
        # sys.executable points somewhere with no "snipux" next to it, so
        # the primary guess must not be trusted blindly.
        monkeypatch.setattr(sys, "executable", str(tmp_path / "python"))
        which_target = tmp_path / "elsewhere" / "snipux"
        which_target.parent.mkdir()
        which_target.write_text("")
        monkeypatch.setattr(shutil, "which", lambda name: str(which_target))

        found = setup_desktop.find_console_script()

        assert found == which_target.resolve()

    def test_returns_none_when_neither_guess_finds_anything(self, tmp_path, monkeypatch):
        monkeypatch.setattr(sys, "executable", str(tmp_path / "python"))
        monkeypatch.setattr(shutil, "which", lambda name: None)

        assert setup_desktop.find_console_script() is None

    def test_finds_the_launcher_by_the_name_asked_for(self, tmp_path, monkeypatch):
        # #52: Windows' shortcuts ask for `snipuxw`, the gui-scripts
        # launcher, while Linux keeps asking for the default `snipux`. pip
        # writes both beside the same interpreter, so the name is the only
        # thing telling them apart.
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        python = bin_dir / "python"
        python.write_text("")
        console = bin_dir / "snipux"
        console.write_text("")
        windowless = bin_dir / "snipuxw"
        windowless.write_text("")
        monkeypatch.setattr(sys, "executable", str(python))

        assert setup_desktop.find_console_script("snipuxw") == windowless.resolve()
        assert setup_desktop.find_console_script() == console.resolve()

    def test_the_path_fallback_searches_for_the_name_asked_for(self, tmp_path, monkeypatch):
        monkeypatch.setattr(sys, "executable", str(tmp_path / "python"))
        searched = []
        monkeypatch.setattr(shutil, "which", lambda name: searched.append(name))

        assert setup_desktop.find_console_script("snipuxw") is None
        assert searched == ["snipuxw"]


class TestRenderDesktopEntry:
    def test_replaces_the_placeholder_exec_line_with_the_real_path(self):
        # str(Path(...)), not a hardcoded "/opt/..." string -- development
        # happens on Windows too (per CLAUDE.md), where Path renders with
        # backslashes, and this only needs to prove the placeholder line
        # became the given path, not assume a separator.
        exec_path = Path("/opt/snipux/bin/snipux")

        rendered = setup_desktop.render_desktop_entry(exec_path)

        assert f"Exec={exec_path}" in rendered
        assert "__SNIPUX_LAUNCHER__" not in rendered
        # The rest of the bundled template is untouched -- this only ever
        # rewrites the one placeholder line.
        assert "Name=Snipux" in rendered
        assert "Type=Application" in rendered
        # SNX-81: names our own icon (installed by install_icons() into the
        # hicolor theme), not org.gnome.Screenshot -- GNOME's own
        # screenshot tool's icon.
        assert "Icon=snipux" in rendered
        assert f"Exec={exec_path} --settings" in rendered
        assert f"Exec={exec_path} --snip" in rendered
        assert "Actions=Snip;History;Settings;Quit;" in rendered
        # What a tray menu is for, where there is no tray.
        assert f"Exec={exec_path} --history" in rendered
        assert f"Exec={exec_path} --quit" in rendered

    def test_autostart_stays_silent_and_has_no_launcher_actions(self):
        exec_path = Path("/opt/snipux/bin/snipux")

        rendered = setup_desktop.render_autostart_entry(exec_path)

        assert f"Exec={exec_path}\n" in rendered
        assert "--settings" not in rendered
        assert "--snip" not in rendered
        assert "Desktop Action" not in rendered
        assert "Actions=" not in rendered


class TestRunSetup:
    def test_reports_and_writes_the_desktop_and_autostart_entries(self, tmp_path, capsys):
        applications_dir = tmp_path / "applications"
        autostart_dir = tmp_path / "autostart"
        exec_path = Path("/opt/snipux/bin/snipux")

        exit_code = setup_desktop.run_setup(
            exec_path=exec_path,
            applications_dir=applications_dir,
            autostart_dir=autostart_dir,
            hicolor_dir=tmp_path / "icons",
        )

        assert exit_code == 0
        desktop_file = applications_dir / "snipux.desktop"
        autostart_file = autostart_dir / "snipux.desktop"
        assert f"Exec={exec_path} --settings" in desktop_file.read_text()
        assert f"Exec={exec_path}\n" in autostart_file.read_text()
        assert desktop_file.read_text() != autostart_file.read_text()

        out = capsys.readouterr().out
        assert f"Desktop entry written to {desktop_file}" in out
        assert f"Autostart entry written to {autostart_file}" in out

    def test_running_twice_leaves_exactly_one_entry_in_each_directory(self, tmp_path):
        applications_dir = tmp_path / "applications"
        autostart_dir = tmp_path / "autostart"
        exec_path = Path("/opt/snipux/bin/snipux")

        setup_desktop.run_setup(
            exec_path=exec_path,
            applications_dir=applications_dir,
            autostart_dir=autostart_dir,
            hicolor_dir=tmp_path / "icons",
        )
        setup_desktop.run_setup(
            exec_path=exec_path,
            applications_dir=applications_dir,
            autostart_dir=autostart_dir,
            hicolor_dir=tmp_path / "icons",
        )

        assert sorted(applications_dir.iterdir()) == [
            applications_dir / "snipux-editor.desktop",
            applications_dir / "snipux.desktop",
        ]
        assert list(autostart_dir.iterdir()) == [autostart_dir / "snipux.desktop"]

    def test_returns_1_and_reports_when_the_console_script_cannot_be_found(
        self, monkeypatch, tmp_path, capsys
    ):
        monkeypatch.setattr(setup_desktop.setup, "find_console_script", lambda: None)

        exit_code = setup_desktop.run_setup(
            applications_dir=tmp_path / "applications",
            autostart_dir=tmp_path / "autostart",
            hicolor_dir=tmp_path / "icons",
        )

        assert exit_code == 1
        err = capsys.readouterr().err
        assert "could not locate the installed snipux console script" in err
        # And nothing was written, since there is no real path to write.
        assert not (tmp_path / "applications").exists()

    def test_a_desktop_entry_write_failure_does_not_stop_the_autostart_step(
        self, tmp_path, monkeypatch, capsys
    ):
        # Simulates a read-only applications_dir -- one step failing must
        # not take the rest down with it, per CLAUDE.md's rule for capture
        # backends applied here.
        applications_dir = tmp_path / "applications"
        autostart_dir = tmp_path / "autostart"
        exec_path = Path("/opt/snipux/bin/snipux")

        real_mkdir = Path.mkdir

        def failing_mkdir(self, *args, **kwargs):
            if self == applications_dir:
                raise PermissionError("no")
            return real_mkdir(self, *args, **kwargs)

        monkeypatch.setattr(Path, "mkdir", failing_mkdir)

        exit_code = setup_desktop.run_setup(
            exec_path=exec_path,
            applications_dir=applications_dir,
            autostart_dir=autostart_dir,
            hicolor_dir=tmp_path / "icons",
        )

        assert exit_code == 0
        assert (autostart_dir / "snipux.desktop").exists()
        out = capsys.readouterr().out
        assert "Note: could not write the desktop entry" in out

    def test_installs_the_hicolor_icon_theme_entries(self, tmp_path):
        hicolor_dir = tmp_path / "icons"

        exit_code = setup_desktop.run_setup(
            exec_path=Path("/opt/snipux/bin/snipux"),
            applications_dir=tmp_path / "applications",
            autostart_dir=tmp_path / "autostart",
            hicolor_dir=hicolor_dir,
        )

        assert exit_code == 0
        installed = {path.name for path in hicolor_dir.glob("*/apps/snipux.png")}
        assert installed == {"snipux.png"}
        # One per vendored size, not just one -- GNOME's app list and the
        # window switcher each ask for a different resolution.
        sizes = {path.parent.parent.name for path in hicolor_dir.glob("*/apps/snipux.png")}
        vendored_sizes = {
            f"{path.stem.split('-')[1]}x{path.stem.split('-')[1]}"
            for path in icons.LOGO_DIR.glob("snipux-*.png")
        }
        assert sizes == vendored_sizes


class TestRunSetupWithAShortcut:
    """`--setup --shortcut` end to end, including the reason the config
    file exists at all: surviving the next `--setup`.
    """

    def _setup(self, tmp_path, **kwargs):
        return setup_desktop.run_setup(
            exec_path=Path("/opt/snipux/bin/snipux"),
            applications_dir=tmp_path / "applications",
            autostart_dir=tmp_path / "autostart",
            hicolor_dir=tmp_path / "icons",
            config_dir=tmp_path / "config",
            **kwargs,
        )

    def test_a_given_shortcut_is_bound_and_remembered(self, tmp_path, monkeypatch):
        bound = []
        monkeypatch.setattr(
            gnome,
            "bind_gnome_shortcut",
            lambda exec_path, shortcut=None, *, action: bound.append((action.name, shortcut))
            or "bound",
        )

        exit_code = self._setup(tmp_path, shortcut="Super+Shift+X")

        assert exit_code == 0
        # The snip shortcut as given, then the others, which nobody
        # mentioned and so are their defaults.
        assert bound == [
            ("snip", "Super+Shift+X"),
            ("record", "Control+Alt+R"),
            ("history", "Control+Alt+H"),
            ("text", "Control+Alt+C"),
            ("draw", "Control+Alt+D"),
        ]
        assert setup_desktop.load_shortcut(tmp_path / "config") == "Super+Shift+X"

    def test_a_later_setup_keeps_it_instead_of_reverting(self, tmp_path, monkeypatch):
        # The whole point: install.sh runs --setup on every install, and
        # without the stored value that would stomp the user's choice back
        # to Super+Shift+S every time.
        bound = []
        monkeypatch.setattr(
            gnome,
            "bind_gnome_shortcut",
            lambda exec_path, shortcut=None, *, action: bound.append((action.name, shortcut))
            or "bound",
        )
        self._setup(tmp_path, shortcut="Alt+Print")

        self._setup(tmp_path)

        snips = [shortcut for name, shortcut in bound if name == "snip"]
        assert snips == ["Alt+Print", "Alt+Print"]

    def test_a_bad_shortcut_fails_before_anything_is_written(self, tmp_path, capsys):
        exit_code = self._setup(tmp_path, shortcut="not a shortcut")

        assert exit_code == 1
        assert "error:" in capsys.readouterr().err
        assert not (tmp_path / "applications").exists()
        assert not setup_desktop.config_path(tmp_path / "config").exists()

    def test_remove_forgets_the_stored_shortcut(self, tmp_path, monkeypatch):
        monkeypatch.setattr(gnome, "unbind_gnome_shortcut", lambda action: "unbound")
        setup_desktop.save_shortcut("Alt+Print", tmp_path / "config")

        setup_desktop.run_remove(
            applications_dir=tmp_path / "applications",
            autostart_dir=tmp_path / "autostart",
            hicolor_dir=tmp_path / "icons",
            config_dir=tmp_path / "config",
        )

        assert not setup_desktop.config_path(tmp_path / "config").exists()

    def test_remove_clears_the_setup_complete_record_too(self, tmp_path, monkeypatch):
        # SNX-95: so a later launch sets up again rather than assuming this
        # install is still set up, the same way it must not keep assuming a
        # shortcut is still bound once --remove has unbound it.
        monkeypatch.setattr(gnome, "unbind_gnome_shortcut", lambda action: "unbound")
        setup_desktop.save_setup_complete(True, tmp_path / "config")
        assert setup_desktop.load_setup_complete(tmp_path / "config") is True

        setup_desktop.run_remove(
            applications_dir=tmp_path / "applications",
            autostart_dir=tmp_path / "autostart",
            hicolor_dir=tmp_path / "icons",
            config_dir=tmp_path / "config",
        )

        assert setup_desktop.load_setup_complete(tmp_path / "config") is False


class TestStartingWithTheSession:
    def _setup(self, tmp_path):
        return setup_desktop.run_setup(
            exec_path=Path("/opt/snipux"),
            applications_dir=tmp_path / "applications",
            autostart_dir=tmp_path / "autostart",
            hicolor_dir=tmp_path / "hicolor",
            config_dir=tmp_path / "config",
            hypr_config_dir=tmp_path / "hypr",
        )

    def test_setup_does_not_put_back_an_entry_turned_off_in_settings(
        self, tmp_path, monkeypatch
    ):
        # `install.sh` runs --setup on every upgrade, and a launch from a new
        # path runs it again.
        monkeypatch.setattr(setup_desktop.setup, "bind_linux_shortcut", lambda *a, **k: "bound")
        setup_desktop.save_tray_toggles({"startup": False}, tmp_path / "config")

        assert self._setup(tmp_path) == 0

        assert not (tmp_path / "autostart" / "snipux.desktop").exists()
        assert (tmp_path / "applications" / "snipux.desktop").exists()

    def test_a_toggle_saved_alone_keeps_the_others(self, tmp_path):
        setup_desktop.save_tray_toggles({"startup": False, "tray": True}, tmp_path)

        setup_desktop.save_tray_toggles({"tray": False}, tmp_path)

        toggles = setup_desktop.load_tray_toggles(tmp_path)
        assert toggles == {"startup": False, "tray": False, "recent": True}

    def test_the_recent_toggle_names_the_real_number(self):
        label = {row[0]: row[1] for row in tokens.TRAY_TOGGLES}["recent"]
        assert f"last {tokens.TRAY_SAVES} " in label


class TestEditorEntries:
    """The editor gets a launcher entry of its own, offered under "Open
    With" for the files it opens -- without setting itself as the default
    for them. The two entries it replaced stay out of sight where they were.
    """

    @staticmethod
    def _setup(tmp_path):
        applications_dir = tmp_path / "applications"
        setup_desktop.run_setup(
            exec_path=Path("/opt/snipux/bin/snipux"),
            applications_dir=applications_dir,
            autostart_dir=tmp_path / "autostart",
            hicolor_dir=tmp_path / "icons",
        )
        return applications_dir

    @staticmethod
    def _fields(path: Path) -> dict[str, str]:
        return dict(
            line.split("=", 1) for line in path.read_text().splitlines() if "=" in line
        )

    def test_the_editor_is_offered_for_its_files(self, tmp_path):
        fields = self._fields(self._setup(tmp_path) / "snipux-editor.desktop")

        assert fields["Name"] == "Snipux Editor"
        # %f: a file chosen under "Open With" is passed straight through.
        assert fields["Exec"] == f"{Path('/opt/snipux/bin/snipux')} --editor %f"
        assert fields["Icon"] == "snipux"
        assert set(filter(None, fields["MimeType"].split(";"))) == {
            "image/png", "image/jpeg", "image/webp", "image/bmp", "image/gif",
            "video/mp4", "video/webm", "video/x-matroska", "video/quicktime",
        }

    def test_one_mime_type_per_suffix_the_editor_opens(self):
        fields = self._fields(PACKAGE_DIR / "snipux-editor.desktop")

        # .jpg and .jpeg share image/jpeg.
        assert len(set(filter(None, fields["MimeType"].split(";")))) == len(
            tokens.EDITOR_IMAGE_SUFFIXES + tokens.EDITOR_RECORDING_SUFFIXES
        ) - 1

    @pytest.mark.parametrize(
        "filename,flag",
        [
            ("snipux-image-editor.desktop", "--image-editor"),
            ("snipux-video-editor.desktop", "--video-editor"),
        ],
    )
    def test_an_old_entry_is_hidden_and_still_opens(self, tmp_path, filename, flag):
        # Deleting it would break a default or a dock pin made with it.
        applications_dir = tmp_path / "applications"
        applications_dir.mkdir()
        (applications_dir / filename).write_text("[Desktop Entry]\nName=old\n")

        fields = self._fields(self._setup(tmp_path) / filename)

        assert fields["NoDisplay"] == "true"
        assert "MimeType" not in fields
        assert fields["Exec"] == f"{Path('/opt/snipux/bin/snipux')} {flag} %f"

    def test_nothing_is_made_the_default_handler(self, tmp_path):
        self._setup(tmp_path)

        written = {path.name for path in tmp_path.rglob("*") if path.is_file()}
        assert "mimeapps.list" not in written

    def test_editor_entries_alone_leave_the_shortcut_and_autostart(self, tmp_path, monkeypatch):
        def must_not_bind(*args, **kwargs):
            raise AssertionError("the shortcut is the user's, not the upgrade's")

        monkeypatch.setattr(setup_desktop.setup, "bind_linux_shortcut", must_not_bind)
        applications_dir = tmp_path / "applications"

        exit_code = setup_desktop.install_editor_entries(
            exec_path=Path("/opt/snipux/bin/snipux"), applications_dir=applications_dir
        )

        assert exit_code == 0
        assert sorted(path.name for path in applications_dir.iterdir()) == [
            "snipux-editor.desktop",
        ]
        assert not (tmp_path / "autostart").exists()

    def test_editor_entries_also_refresh_the_app_icon(self, tmp_path):
        # An upgrade that redrew the icon must reach the theme, or the app
        # grid keeps the old one.
        applications_dir = tmp_path / "share" / "applications"

        setup_desktop.install_editor_entries(
            exec_path=Path("/opt/snipux/bin/snipux"), applications_dir=applications_dir
        )

        assert (tmp_path / "share" / "icons" / "hicolor" / "256x256" / "apps" / "snipux.png").is_file()

    def test_the_file_list_is_shown_until_it_is_hidden(self, tmp_path):
        assert setup_desktop.load_editor_sidebar(tmp_path) is True

        setup_desktop.save_editor_sidebar(False, tmp_path)

        assert setup_desktop.load_editor_sidebar(tmp_path) is False

    def test_remove_deletes_it_and_the_ones_it_replaced(self, tmp_path):
        applications_dir = self._setup(tmp_path)
        for filename in setup_desktop.RETIRED_EDITOR_ENTRIES:
            (applications_dir / filename).write_text("[Desktop Entry]\n")

        setup_desktop.run_remove(
            applications_dir=applications_dir,
            autostart_dir=tmp_path / "autostart",
            hicolor_dir=tmp_path / "icons",
            config_dir=tmp_path / "config",
        )

        assert list(applications_dir.iterdir()) == []


class TestRunRemove:
    """SNX-83: `run_remove()` is `run_setup()`'s exact counterpart --
    everything it writes, `--remove` deletes -- so `pipx uninstall snipux`
    doesn't leave a dead autostart entry, a dead keybinding, and a ghost
    application-list entry behind.
    """

    def test_removes_the_desktop_and_autostart_entries_and_reports_it(
        self, tmp_path, capsys
    ):
        applications_dir = tmp_path / "applications"
        autostart_dir = tmp_path / "autostart"
        exec_path = Path("/opt/snipux/bin/snipux")
        setup_desktop.run_setup(
            exec_path=exec_path,
            applications_dir=applications_dir,
            autostart_dir=autostart_dir,
            hicolor_dir=tmp_path / "icons",
        )
        capsys.readouterr()  # discard --setup's own output

        exit_code = setup_desktop.run_remove(
            applications_dir=applications_dir,
            autostart_dir=autostart_dir,
            hicolor_dir=tmp_path / "icons",
        )

        assert exit_code == 0
        assert not (applications_dir / "snipux.desktop").exists()
        assert not (autostart_dir / "snipux.desktop").exists()
        out = capsys.readouterr().out
        assert f"Desktop entry removed from {applications_dir / 'snipux.desktop'}" in out
        assert f"Autostart entry removed from {autostart_dir / 'snipux.desktop'}" in out

    def test_removes_the_installed_icons(self, tmp_path):
        hicolor_dir = tmp_path / "icons"
        setup_desktop.run_setup(
            exec_path=Path("/opt/snipux/bin/snipux"),
            applications_dir=tmp_path / "applications",
            autostart_dir=tmp_path / "autostart",
            hicolor_dir=hicolor_dir,
        )
        assert list(hicolor_dir.glob("*/apps/snipux.png"))  # sanity: setup wrote some

        setup_desktop.run_remove(
            applications_dir=tmp_path / "applications",
            autostart_dir=tmp_path / "autostart",
            hicolor_dir=hicolor_dir,
        )

        assert list(hicolor_dir.glob("*/apps/snipux.png")) == []

    def test_running_it_when_nothing_was_ever_set_up_reports_absence_not_failure(
        self, tmp_path, capsys, monkeypatch
    ):
        monkeypatch.setattr(shutil, "which", lambda name: None)

        exit_code = setup_desktop.run_remove(
            applications_dir=tmp_path / "applications",
            autostart_dir=tmp_path / "autostart",
            hicolor_dir=tmp_path / "icons",
        )

        assert exit_code == 0
        out = capsys.readouterr().out
        assert "not found" in out
        assert "nothing to remove" in out.lower()

    def test_running_it_twice_is_harmless(self, tmp_path, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda name: None)
        applications_dir = tmp_path / "applications"
        autostart_dir = tmp_path / "autostart"
        exec_path = Path("/opt/snipux/bin/snipux")
        setup_desktop.run_setup(
            exec_path=exec_path,
            applications_dir=applications_dir,
            autostart_dir=autostart_dir,
            hicolor_dir=tmp_path / "icons",
        )

        first = setup_desktop.run_remove(
            applications_dir=applications_dir,
            autostart_dir=autostart_dir,
            hicolor_dir=tmp_path / "icons",
        )
        second = setup_desktop.run_remove(
            applications_dir=applications_dir,
            autostart_dir=autostart_dir,
            hicolor_dir=tmp_path / "icons",
        )

        assert first == 0
        assert second == 0
        assert not (applications_dir / "snipux.desktop").exists()

    def test_a_step_that_cannot_be_done_still_lets_the_rest_complete(
        self, tmp_path, monkeypatch, capsys
    ):
        # Simulates a read-only applications_dir at removal time -- one step
        # failing must not take the rest down with it, per CLAUDE.md's rule
        # for capture backends applied here.
        applications_dir = tmp_path / "applications"
        autostart_dir = tmp_path / "autostart"
        exec_path = Path("/opt/snipux/bin/snipux")
        setup_desktop.run_setup(
            exec_path=exec_path,
            applications_dir=applications_dir,
            autostart_dir=autostart_dir,
            hicolor_dir=tmp_path / "icons",
        )

        real_unlink = Path.unlink

        def failing_unlink(self, *args, **kwargs):
            if self == applications_dir / "snipux.desktop":
                raise PermissionError("no")
            return real_unlink(self, *args, **kwargs)

        monkeypatch.setattr(Path, "unlink", failing_unlink)

        exit_code = setup_desktop.run_remove(
            applications_dir=applications_dir,
            autostart_dir=autostart_dir,
            hicolor_dir=tmp_path / "icons",
        )

        assert exit_code == 0
        assert not (autostart_dir / "snipux.desktop").exists()
        out = capsys.readouterr().out
        assert "Note: could not remove the desktop entry" in out


class TestNoTestCanReachTheRealHome:
    """Every place `setup_desktop` falls back to when a caller names no
    directory is inside a folder made for this test (conftest's
    `_isolated_home`). A run of this suite once removed the developer's
    Hyprland shortcut through one of these fallbacks; this is the check
    that it cannot again, whatever a test forgets to pass.
    """

    @pytest.fixture
    def home(self, _isolated_home) -> Path:
        return _isolated_home

    def _outside_the_real_home(self, path: Path, home: Path) -> None:
        resolved = path.resolve()
        assert resolved.is_relative_to(home.resolve()), resolved
        assert resolved != REAL_HOME.resolve()

    def test_home_itself_is_a_folder_of_this_tests(self, home):
        self._outside_the_real_home(Path.home(), home)
        self._outside_the_real_home(Path(os.path.expanduser("~")), home)

    def test_the_hyprland_bindings_are_not_this_machines(self, home):
        self._outside_the_real_home(hyprland.hyprland_config_dir(), home)

    def test_the_config_file_is_not_this_machines(self, tmp_path):
        # `_isolated_config` already sends this one to the test's own
        # `tmp_path`, ahead of any home.
        self._outside_the_real_home(setup_desktop.config_path(), tmp_path)

    def test_the_save_folders_are_not_this_machines(self, home):
        self._outside_the_real_home(setup_desktop.default_save_folder(), home)

    def test_removing_the_shortcut_with_no_folder_named_edits_nothing_real(
        self, home, monkeypatch
    ):
        # The call that did the damage, made the way it was made: no
        # directory passed, in a Hyprland session.
        monkeypatch.setenv("HYPRLAND_INSTANCE_SIGNATURE", "test")
        bindings = hyprland.hyprland_config_dir() / "bindings.lua"
        bindings.parent.mkdir(parents=True)
        bindings.write_text(
            f"{hyprconfig.LUA_BEGIN}\nbind\n{hyprconfig.LUA_END}\n"
        )
        monkeypatch.setattr(subprocess, "run", Mock())

        setup_desktop.unbind_linux_shortcut()

        self._outside_the_real_home(bindings, home)
        assert hyprconfig.LUA_BEGIN not in bindings.read_text()


class TestAPathThatNeedsQuoting:
    """An AppImage kept in "~/My Apps (new)" was installed as a launcher, an
    autostart entry and a shortcut that all did nothing."""

    AWKWARD = [
        "/home/me/My Apps (new)/Snipux.AppImage",
        "/home/me/50% off/snipux",
        "/home/me/it's/a \"quoted\" $HOME `x`/snipux",
    ]

    @staticmethod
    def _argv(entry: str) -> list[list[str]]:
        """Every `Exec=` in `entry` as a launcher would split it: the file's
        escaping undone, then the shell-like quoting, then field codes."""
        lines = [line[len("Exec="):] for line in entry.splitlines() if line.startswith("Exec=")]
        commands = [
            [
                word.replace("%%", "%")
                # shlex leaves \$ and \` inside double quotes alone, where a
                # shell and GLib both read them as the bare character.
                for word in shlex.split(
                    re.sub(r"\\([$`])", r"\1", re.sub(r"\\(.)", r"\1", line))
                )
                if word != "%f"
            ]
            for line in lines
        ]
        return [words[1:] if words[0] == "env" else words for words in commands]

    @pytest.mark.parametrize("path", AWKWARD)
    def test_the_launcher_names_it(self, path):
        commands = self._argv(setup_desktop.render_desktop_entry(PurePosixPath(path)))

        assert commands and all(command[0] == path for command in commands)
        assert ["--settings"] in [command[1:] for command in commands]

    @pytest.mark.parametrize("path", AWKWARD)
    def test_the_autostart_entry_names_it(self, path):
        entry = setup_desktop.render_autostart_entry(PurePosixPath(path))

        assert self._argv(entry) == [[path]]

    def test_the_editors_file_argument_stays_outside_the_quotes(self):
        entry = setup_desktop.render_desktop_entry(
            PurePosixPath("/a b/snipux"), PACKAGE_DIR / setup_desktop.EDITOR_ENTRY
        )

        assert 'Exec="/a b/snipux" --editor %f' in entry

    def test_a_plain_path_is_written_plain(self):
        entry = setup_desktop.render_desktop_entry(PurePosixPath("/usr/bin/snipux"))

        assert "Exec=/usr/bin/snipux --settings\n" in entry

    @pytest.mark.parametrize("path", AWKWARD)
    def test_the_gnome_shortcut_runs_it(self, path, monkeypatch):
        commands = []

        def run(command, **_kwargs):
            commands.append(command)
            return subprocess.CompletedProcess(command, 0, stdout="@as []\n")

        monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
        monkeypatch.setattr(subprocess, "run", run)

        report = setup_desktop.bind_gnome_shortcut(PurePosixPath(path), "Super+Shift+S")

        (value,) = [command[-1] for command in commands if command[-2] == "command"]
        if value.startswith('"'):
            # gsettings takes the outer quotes off, and refuses a value that
            # starts with a quote and does not end with it.
            assert value.endswith('"')
            value = re.sub(r"\\(.)", r"\1", value[1:-1])
        assert shlex.split(value) == [path, "--snip"]
        assert setup_desktop.shortcut_problem(report) is None
