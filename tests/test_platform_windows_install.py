"""Installing and removing Snipux on Windows (SNX-92, SNX-103).

These fake `create_shortcut` wholesale: "prove the orchestration reaches the
real mechanism, which has its own tests", the same split `TestLinuxPlatform`
draws around `setup_desktop.run_setup`.
"""

import pathlib
import shutil
import sys
from pathlib import Path

import pytest

from snipux import setup_desktop
from snipux.platform import linux, windows, windows_portable
from snipux.platform.windows import (
    console,
    folders,
    launcher as launcher_module,
    shell_link,
    stable_copy,
)


class TestPortableSelfInstall:
    """SNX-103: `ensure_stable_copy()`/`portable_exe_path()`/
    `_remove_stable_copy()` -- what relocates a portable `snipux.exe` to
    `%LOCALAPPDATA%\\snipux\\snipux.exe` before any shortcut is ever built,
    so the Start Menu/Startup entries `TestWindowsDesktopIntegration`
    covers below survive the original download being moved or deleted.

    `sys.frozen`/`sys.executable` are monkeypatched directly on the shared
    `sys` module (`sys` *is* `sys`) -- the same pattern this file's
    `TestReattachConsole` already uses for `sys.platform` -- since that is
    the only thing PyInstaller actually sets to mark a frozen build; there
    is no fake to inject instead.
    """

    def _use_tmp_local_app_data(self, monkeypatch, tmp_path):
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))

    def _make_frozen(self, monkeypatch, exe_path: Path) -> None:
        exe_path.parent.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "executable", str(exe_path))

    def test_a_non_portable_build_is_a_noop(self, monkeypatch, tmp_path):
        # AC: "none of this happens for a pip or pipx install" -- neither
        # sets sys.frozen, so this must return before touching the
        # filesystem at all.
        self._use_tmp_local_app_data(monkeypatch, tmp_path)
        monkeypatch.setattr(sys, "frozen", False, raising=False)

        assert stable_copy.ensure_stable_copy() is None
        assert not (tmp_path / "Local" / "snipux" / "snipux.exe").exists()

    def test_first_run_copies_itself_to_the_stable_location_before_anything_else(
        self, monkeypatch, tmp_path
    ):
        self._use_tmp_local_app_data(monkeypatch, tmp_path)
        download = tmp_path / "Downloads" / "snipux.exe"
        self._make_frozen(monkeypatch, download)
        download.write_bytes(b"v1-bytes")

        result = stable_copy.ensure_stable_copy()

        target = tmp_path / "Local" / "snipux" / "snipux.exe"
        assert result == target
        assert target.read_bytes() == b"v1-bytes"

    def test_a_folder_build_never_copies_its_exe_over_the_install(self, monkeypatch, tmp_path):
        # The installer's build keeps its libraries in `_internal` beside the
        # exe; the exe copied on its own over a working install could not
        # start.
        self._use_tmp_local_app_data(monkeypatch, tmp_path)
        exe = tmp_path / "dist" / "snipux" / "snipux.exe"
        self._make_frozen(monkeypatch, exe)
        exe.write_bytes(b"bootloader")
        monkeypatch.setattr(sys, "_MEIPASS", str(exe.parent / "_internal"), raising=False)
        target = tmp_path / "Local" / "snipux" / "snipux.exe"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"the-installed-one")

        assert stable_copy.ensure_stable_copy() is None
        assert target.read_bytes() == b"the-installed-one"

    def test_running_the_installed_copy_does_not_copy_itself_again(self, monkeypatch, tmp_path):
        self._use_tmp_local_app_data(monkeypatch, tmp_path)
        target = tmp_path / "Local" / "snipux" / "snipux.exe"
        self._make_frozen(monkeypatch, target)
        target.write_bytes(b"already-installed")

        def _must_not_copy(*args, **kwargs):
            raise AssertionError("must not copy the installed exe onto itself")

        monkeypatch.setattr(shutil, "copy2", _must_not_copy)

        result = stable_copy.ensure_stable_copy()

        assert result == target
        assert target.read_bytes() == b"already-installed"

    def test_rerunning_the_same_download_does_not_recopy_or_nest_directories(
        self, monkeypatch, tmp_path
    ):
        self._use_tmp_local_app_data(monkeypatch, tmp_path)
        download = tmp_path / "Downloads" / "snipux.exe"
        self._make_frozen(monkeypatch, download)
        download.write_bytes(b"same-build-bytes")
        target_dir = tmp_path / "Local" / "snipux"
        target_dir.mkdir(parents=True)
        target = target_dir / "snipux.exe"
        target.write_bytes(b"same-build-bytes")  # same size -- already up to date

        def _must_not_copy(*args, **kwargs):
            raise AssertionError("must not recopy an unchanged download")

        monkeypatch.setattr(shutil, "copy2", _must_not_copy)

        result = stable_copy.ensure_stable_copy()

        assert result == target
        assert [p.name for p in target_dir.iterdir()] == ["snipux.exe"]

    def test_a_newer_version_replaces_the_older_install_rather_than_nesting(
        self, monkeypatch, tmp_path
    ):
        self._use_tmp_local_app_data(monkeypatch, tmp_path)
        download = tmp_path / "Downloads" / "snipux-new.exe"
        self._make_frozen(monkeypatch, download)
        download.write_bytes(b"v2-bytes-a-different-length")
        target_dir = tmp_path / "Local" / "snipux"
        target_dir.mkdir(parents=True)
        target = target_dir / "snipux.exe"
        target.write_bytes(b"v1")

        result = stable_copy.ensure_stable_copy()

        assert result == target
        assert target.read_bytes() == b"v2-bytes-a-different-length"
        # Replaced in place, under the one fixed filename -- not left
        # alongside a second, older copy.
        assert [p.name for p in target_dir.iterdir()] == ["snipux.exe"]

    def test_deleting_the_original_download_afterwards_leaves_the_copy_working(
        self, monkeypatch, tmp_path
    ):
        self._use_tmp_local_app_data(monkeypatch, tmp_path)
        download = tmp_path / "Downloads" / "snipux.exe"
        self._make_frozen(monkeypatch, download)
        download.write_bytes(b"v1-bytes")
        target = stable_copy.ensure_stable_copy()

        download.unlink()

        assert target.exists()
        assert target.read_bytes() == b"v1-bytes"

    def test_a_copy_failure_is_a_note_not_a_crash(self, monkeypatch, tmp_path, capsys):
        self._use_tmp_local_app_data(monkeypatch, tmp_path)
        download = tmp_path / "Downloads" / "snipux.exe"
        self._make_frozen(monkeypatch, download)
        download.write_bytes(b"v1-bytes")

        def _boom(*args, **kwargs):
            raise OSError("disk full")

        monkeypatch.setattr(shutil, "copy2", _boom)

        result = stable_copy.ensure_stable_copy()

        assert result is None
        assert "could not copy" in capsys.readouterr().err

    def test_removing_the_relocated_copy(self, monkeypatch, tmp_path):
        self._use_tmp_local_app_data(monkeypatch, tmp_path)
        exe_path = tmp_path / "Local" / "snipux" / "snipux.exe"
        exe_path.parent.mkdir(parents=True)
        exe_path.write_bytes(b"x")

        assert stable_copy.remove_stable_copy(exe_path) is True
        assert not exe_path.exists()

    def test_removing_a_copy_that_was_never_installed_is_harmless(self, tmp_path, capsys):
        exe_path = tmp_path / "snipux" / "snipux.exe"

        result = stable_copy.remove_stable_copy(exe_path)

        assert result is True
        assert "nothing to remove" in capsys.readouterr().out

    def test_removing_the_folder_build_takes_its_libraries_too(self, monkeypatch, tmp_path):
        exe_path = tmp_path / "Local" / "snipux" / "snipux.exe"
        (exe_path.parent / "_internal" / "PySide6").mkdir(parents=True)
        (exe_path.parent / "_internal" / "PySide6" / "Qt6Core.dll").write_bytes(b"qt")
        exe_path.write_bytes(b"x")
        (exe_path.parent / "snipux.ico").write_bytes(b"icon")

        assert stable_copy.remove_stable_copy(exe_path) is True

        # The icon is another step's to remove.
        assert [p.name for p in exe_path.parent.iterdir()] == ["snipux.ico"]

    def test_a_running_folder_build_keeps_its_libraries(self, monkeypatch, tmp_path, capsys):
        # Windows will not delete the exe of a running process. Deleting
        # the libraries anyway would leave an exe that cannot start.
        exe_path = tmp_path / "Local" / "snipux" / "snipux.exe"
        (exe_path.parent / "_internal").mkdir(parents=True)
        exe_path.write_bytes(b"x")

        def running(self, *args, **kwargs):
            raise PermissionError("access is denied")

        monkeypatch.setattr(pathlib.Path, "unlink", running)

        assert stable_copy.remove_stable_copy(exe_path) is False
        assert (exe_path.parent / "_internal").is_dir()
        assert "could not remove" in capsys.readouterr().out

    def test_the_portable_exe_never_overwrites_the_installers_exe(self, monkeypatch, tmp_path):
        # Both downloads use this folder. The single file copied over the
        # installed exe left an install the uninstaller and the updater
        # still took for theirs.
        self._use_tmp_local_app_data(monkeypatch, tmp_path)
        download = tmp_path / "Downloads" / "snipux.exe"
        self._make_frozen(monkeypatch, download)
        download.write_bytes(b"the-whole-single-file-exe")
        target = tmp_path / "Local" / "snipux" / "snipux.exe"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"installed")
        (target.parent / "unins000.exe").write_bytes(b"uninstaller")

        # The installed exe, so the shortcuts stay on it.
        assert stable_copy.ensure_stable_copy() == target
        assert target.read_bytes() == b"installed"

    def test_removing_leaves_the_installers_install_to_its_uninstaller(
        self, monkeypatch, tmp_path, capsys
    ):
        exe_path = tmp_path / "Local" / "snipux" / "snipux.exe"
        (exe_path.parent / "_internal").mkdir(parents=True)
        exe_path.write_bytes(b"installed")
        (exe_path.parent / "unins000.exe").write_bytes(b"uninstaller")

        assert stable_copy.remove_stable_copy(exe_path) is True

        assert exe_path.read_bytes() == b"installed"
        assert (exe_path.parent / "_internal").is_dir()
        assert "uninstall Snipux" in capsys.readouterr().out

    def test_the_install_folder_can_be_pointed_somewhere_else(self, monkeypatch, tmp_path):
        # What lets a build's first run be tried without touching the
        # install the machine really has.
        self._use_tmp_local_app_data(monkeypatch, tmp_path)
        monkeypatch.setenv("SNIPUX_INSTALL_DIR", str(tmp_path / "elsewhere"))

        assert folders.portable_exe_path() == tmp_path / "elsewhere" / "snipux.exe"

    def test_the_hand_off_goes_to_the_stable_exe_with_the_launchs_arguments(self, monkeypatch, tmp_path):
        self._use_tmp_local_app_data(monkeypatch, tmp_path)
        asked = []
        monkeypatch.setattr(
            windows_portable,
            "hand_off",
            lambda target, arguments, **kwargs: asked.append((target, arguments)) or 7,
        )

        assert windows.WindowsPlatform().hand_off_to_stable_install(["--snip"]) == 7
        assert asked == [(tmp_path / "Local" / "snipux" / "snipux.exe", ["--snip"])]

    def test_the_console_is_joined_only_when_the_stable_exe_is_about_to_start(
        self, monkeypatch, tmp_path
    ):
        # Installing starts the new copy once to prove it runs. Joined any
        # earlier, that trial run would print its --help into the terminal.
        self._use_tmp_local_app_data(monkeypatch, tmp_path)
        order = []
        monkeypatch.setattr(
            console, "reattach_console", lambda *, attach: order.append(("console", attach))
        )

        def hand_off(target, arguments, *, before_start):
            order.append("installed")
            before_start()
            order.append("started")
            return 0

        monkeypatch.setattr(windows_portable, "hand_off", hand_off)

        windows.WindowsPlatform().hand_off_to_stable_install(["--list-backends"])

        assert order == ["installed", ("console", True), "started"]

    def test_only_the_portable_exe_hands_off(self):
        # This test process is not a frozen build of any kind.
        assert windows.WindowsPlatform().hand_off_to_stable_install(["--snip"]) is None
        assert linux.LinuxPlatform().hand_off_to_stable_install(["--snip"]) is None

    def test_ensure_stable_install_forwards_to_ensure_stable_copy(self, monkeypatch):
        monkeypatch.setattr(stable_copy, "ensure_stable_copy", lambda: Path("C:/stable/snipux.exe"))

        assert windows.WindowsPlatform().ensure_stable_install() == Path("C:/stable/snipux.exe")


class TestWindowsDesktopIntegration:
    """AC: `snipux --setup`/`snipux --remove` on Windows create/remove a
    Start Menu entry and a Startup (login) entry, both showing the snipux
    icon, and running either command twice is harmless. `create_shortcut`
    is faked here (see `TestCreateShortcut` above for its own real COM
    coverage) so these tests are about `install_desktop_integration`'s/
    `remove_desktop_integration`'s own orchestration: which paths, which
    order, which failures are fatal.
    """

    def _use_tmp_dirs(self, monkeypatch, tmp_path):
        monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
        monkeypatch.setattr(setup_desktop, "config_path", lambda config_dir=None: tmp_path / "config.json")
        # Neither this machine's own install metadata nor its PATH may decide
        # which launcher these tests see -- see TestWindowlessLauncher.
        monkeypatch.setattr(launcher_module, "windowless_launcher", lambda: None)
        monkeypatch.setattr(
            setup_desktop,
            "find_console_script",
            lambda name="snipux": Path(f"C:/snipux/{name}.exe"),
        )

    def test_writes_a_start_menu_and_a_startup_shortcut(self, monkeypatch, tmp_path):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        created = []
        monkeypatch.setattr(
            shell_link,
            "create_shortcut",
            lambda lnk, target, **kw: created.append((lnk, target)) or True,
        )

        exit_code = windows.WindowsPlatform().install_desktop_integration()

        assert exit_code == 0
        start_menu = tmp_path / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        assert [lnk for lnk, _target in created] == [
            start_menu / "snipux.lnk",
            start_menu / "Startup" / "snipux.lnk",
            start_menu / "Snipux Editor.lnk",
        ]
        assert {target for _lnk, target in created} == {Path("C:/snipux/snipuxw.exe")}

    def test_both_shortcuts_launch_snipuxw_and_never_the_console_script(
        self, monkeypatch, tmp_path
    ):
        # #52: `snipux.exe` is pip's console stub. A shortcut pointed at it
        # opens a console that sits there for as long as Snipux runs, and
        # closing that console closes Snipux.
        self._use_tmp_dirs(monkeypatch, tmp_path)
        launcher = Path("C:/Python312/Scripts/snipuxw.exe")
        monkeypatch.setattr(launcher_module, "windowless_launcher", lambda: launcher)
        asked_for = []
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": asked_for.append(name)
        )
        targets = []
        monkeypatch.setattr(
            shell_link, "create_shortcut", lambda lnk, target, **kw: targets.append(target) or True
        )

        windows.WindowsPlatform().install_desktop_integration()

        assert targets == [launcher] * 3
        assert asked_for == []

    def test_falls_back_to_looking_up_snipuxw_by_name(self, monkeypatch, tmp_path):
        # No RECORD to read it from (e.g. a frozen build, or an installer
        # that wrote none): find_console_script() still knows the frozen
        # case and PATH -- but it has to be asked for snipuxw by name.
        self._use_tmp_dirs(monkeypatch, tmp_path)
        asked_for = []

        def find(name="snipux"):
            asked_for.append(name)
            return Path(f"C:/snipux/{name}.exe")

        monkeypatch.setattr(setup_desktop, "find_console_script", find)
        monkeypatch.setattr(shell_link, "create_shortcut", lambda *a, **kw: True)

        windows.WindowsPlatform().install_desktop_integration()

        assert asked_for == ["snipuxw"]

    def test_says_nothing_about_the_shortcut_needing_a_restart(self, monkeypatch, tmp_path, capsys):
        """SNX-101: `AppController.run_first_launch_setup()` calls this from
        the already-resident process, and only after
        `install_hotkey_listener()` has already bound the shortcut in that
        same process -- so by the time this runs, the shortcut is already
        live, not "pending until next start". This function must not claim
        otherwise (or say anything about the shortcut's registration status
        at all -- that is `bind_shortcut()`'s own return value to report,
        surfaced through the tray/Settings, not a console line here).
        """
        self._use_tmp_dirs(monkeypatch, tmp_path)
        monkeypatch.setattr(shell_link, "create_shortcut", lambda *a, **kw: True)

        windows.WindowsPlatform().install_desktop_integration()

        output = capsys.readouterr().out
        assert "restart" not in output.lower()
        assert "next time" not in output.lower()
        assert "registered" not in output.lower()

    def test_writes_the_icon_before_the_shortcuts_point_at_it(self, monkeypatch, tmp_path):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        monkeypatch.setattr(setup_desktop, "render_ico", lambda: b"icon-bytes")
        icon_paths = []
        monkeypatch.setattr(
            shell_link,
            "create_shortcut",
            lambda lnk, target, icon_path=None, **kw: icon_paths.append(icon_path) or True,
        )

        windows.WindowsPlatform().install_desktop_integration()

        expected_icon = tmp_path / "Local" / "snipux" / "snipux.ico"
        assert expected_icon.read_bytes() == b"icon-bytes"
        assert icon_paths == [expected_icon] * 3

    def test_missing_launcher_is_fatal(self, monkeypatch, tmp_path):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        monkeypatch.setattr(setup_desktop, "find_console_script", lambda name="snipux": None)
        monkeypatch.setattr(shell_link, "create_shortcut", lambda *a, **kw: True)

        exit_code = windows.WindowsPlatform().install_desktop_integration()

        assert exit_code == 1

    def test_a_shortcut_failing_to_write_does_not_stop_the_other(self, monkeypatch, tmp_path):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        calls = []

        def flaky_create(lnk, target, **kw):
            calls.append(lnk)
            return "Startup" not in str(lnk)  # the Start Menu one fails

        monkeypatch.setattr(shell_link, "create_shortcut", flaky_create)

        exit_code = windows.WindowsPlatform().install_desktop_integration()

        assert exit_code == 0
        assert len(calls) == 3  # all attempted despite one failing

    def test_an_invalid_shortcut_is_rejected_before_writing_anything(self, monkeypatch, tmp_path):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        monkeypatch.setattr(shell_link, "create_shortcut", lambda *a, **kw: True)

        exit_code = windows.WindowsPlatform().install_desktop_integration(shortcut="S")

        assert exit_code == 1

    def test_a_valid_shortcut_is_remembered(self, monkeypatch, tmp_path):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        monkeypatch.setattr(shell_link, "create_shortcut", lambda *a, **kw: True)

        windows.WindowsPlatform().install_desktop_integration(shortcut="Control+Alt+X")

        assert setup_desktop.load_shortcut() == "Control+Alt+X"

    def test_running_setup_twice_is_harmless(self, monkeypatch, tmp_path):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        monkeypatch.setattr(shell_link, "create_shortcut", lambda *a, **kw: True)

        first = windows.WindowsPlatform().install_desktop_integration()
        second = windows.WindowsPlatform().install_desktop_integration()

        assert first == 0
        assert second == 0

    def test_a_portable_build_points_both_shortcuts_at_the_relocated_copy(
        self, monkeypatch, tmp_path
    ):
        # SNX-103: a frozen build's own exec_path (find_console_script()
        # returning wherever it was launched from) must be swapped out for
        # `ensure_stable_copy()`'s stable path before either shortcut is
        # written -- not the original, possibly-in-Downloads location.
        self._use_tmp_dirs(monkeypatch, tmp_path)
        download = tmp_path / "Downloads" / "snipux.exe"
        download.parent.mkdir(parents=True)
        download.write_bytes(b"portable-build-bytes")
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "executable", str(download))
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": download.resolve()
        )
        created = []
        monkeypatch.setattr(
            shell_link,
            "create_shortcut",
            lambda lnk, target, **kw: created.append((lnk, target)) or True,
        )

        exit_code = windows.WindowsPlatform().install_desktop_integration()

        assert exit_code == 0
        stable_copy = tmp_path / "Local" / "snipux" / "snipux.exe"
        assert {target for _lnk, target in created} == {stable_copy}
        assert stable_copy.read_bytes() == b"portable-build-bytes"

    def test_remove_deletes_both_shortcuts_and_the_icon(self, monkeypatch, tmp_path):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        monkeypatch.setattr(shell_link, "create_shortcut", lambda *a, **kw: True)
        windows.WindowsPlatform().install_desktop_integration()
        start_menu = tmp_path / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        icon_path = tmp_path / "Local" / "snipux" / "snipux.ico"
        assert icon_path.exists()  # install_desktop_integration() just wrote a real one

        exit_code = windows.WindowsPlatform().remove_desktop_integration()

        assert exit_code == 0
        assert not (start_menu / "snipux.lnk").exists()
        assert not (start_menu / "Startup" / "snipux.lnk").exists()
        assert not icon_path.exists()

    def test_remove_deletes_the_relocated_portable_copy(self, monkeypatch, tmp_path):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        monkeypatch.setattr(shell_link, "create_shortcut", lambda *a, **kw: True)
        exe_dir = tmp_path / "Local" / "snipux"
        exe_dir.mkdir(parents=True)
        exe_path = exe_dir / "snipux.exe"
        exe_path.write_bytes(b"installed-copy")

        exit_code = windows.WindowsPlatform().remove_desktop_integration()

        assert exit_code == 0
        assert not exe_path.exists()

    def test_remove_forgets_the_remembered_shortcut(self, monkeypatch, tmp_path):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        setup_desktop.save_shortcut("Alt+Print")

        windows.WindowsPlatform().remove_desktop_integration()

        assert setup_desktop.load_shortcut() == setup_desktop.DEFAULT_SHORTCUT

    def test_running_remove_twice_is_harmless(self, monkeypatch, tmp_path):
        self._use_tmp_dirs(monkeypatch, tmp_path)

        first = windows.WindowsPlatform().remove_desktop_integration()
        second = windows.WindowsPlatform().remove_desktop_integration()

        assert first == 0
        assert second == 0


class TestWindowsEditorIntegration:
    """The editor on Windows: a Start Menu shortcut, and per-user
    "Open with" entries for the files it opens -- written by `--setup`,
    gone after `--remove`, and never set as the default handler. The registry is
    conftest's `FakeRegistry`, never this machine's.
    """

    _use_tmp_dirs = TestWindowsDesktopIntegration._use_tmp_dirs

    def test_the_editor_gets_a_start_menu_shortcut_passing_its_flag(self, monkeypatch, tmp_path):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        created = {}
        monkeypatch.setattr(
            shell_link,
            "create_shortcut",
            lambda lnk, target, **kw: created.update({lnk.name: kw}) or True,
        )

        windows.WindowsPlatform().install_desktop_integration()

        assert created["Snipux Editor.lnk"]["arguments"] == "--editor"
        assert created["snipux.lnk"]["arguments"] == ""

    def test_the_editor_shortcut_has_its_own_app_id(self, monkeypatch, tmp_path):
        # The Start Menu shows one entry per AppUserModelID: shortcuts that
        # share Snipux's are folded into it and can't be found in search.
        self._use_tmp_dirs(monkeypatch, tmp_path)
        created = {}
        monkeypatch.setattr(
            shell_link,
            "create_shortcut",
            lambda lnk, target, **kw: created.update({lnk.name: kw}) or True,
        )

        windows.WindowsPlatform().install_desktop_integration()

        ids = {name: kw.get("app_id", shell_link.APP_USER_MODEL_ID) for name, kw in created.items()}
        assert ids["snipux.lnk"] == shell_link.APP_USER_MODEL_ID
        assert ids["Snipux Editor.lnk"] == "CydoEntis.Snipux.Editor"

    def test_the_two_shortcuts_it_replaced_are_deleted(self, monkeypatch, tmp_path):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        monkeypatch.setattr(shell_link, "create_shortcut", lambda *a, **kw: True)
        start_menu = folders.start_menu_dir()
        start_menu.mkdir(parents=True, exist_ok=True)
        old = [start_menu / f"Snipux {kind} Editor.lnk" for kind in ("Image", "Video")]
        for lnk in old:
            lnk.write_bytes(b"lnk")

        windows.WindowsPlatform().install_editor_integration()

        assert not any(lnk.exists() for lnk in old)

    @pytest.mark.parametrize(
        "suffix,progid,flag",
        [
            (".png", "Snipux.ImageEditor", "--image-editor"),
            (".jpeg", "Snipux.ImageEditor", "--image-editor"),
            (".mp4", "Snipux.VideoEditor", "--video-editor"),
            (".mkv", "Snipux.VideoEditor", "--video-editor"),
        ],
    )
    def test_setup_offers_snipux_under_open_with(
        self, monkeypatch, tmp_path, fake_registry, suffix, progid, flag
    ):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        monkeypatch.setattr(shell_link, "create_shortcut", lambda *a, **kw: True)

        windows.WindowsPlatform().install_desktop_integration()

        classes = r"Software\Classes"
        assert fake_registry.value(rf"{classes}\{suffix}\OpenWithProgids", progid) == ""
        command = fake_registry.value(rf"{classes}\{progid}\shell\open\command", "")
        assert command == f'"{Path("C:/snipux/snipuxw.exe")}" {flag} "%1"'
        assert fake_registry.value(
            rf"{classes}\Applications\snipuxw.exe\SupportedTypes", suffix
        ) == ""
        assert fake_registry.value(
            rf"{classes}\Applications\snipuxw.exe", "FriendlyAppName"
        ) == "Snipux"

    def test_setup_never_touches_the_default_handler(self, monkeypatch, tmp_path, fake_registry):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        monkeypatch.setattr(shell_link, "create_shortcut", lambda *a, **kw: True)

        windows.WindowsPlatform().install_desktop_integration()

        for key, values in fake_registry.keys.items():
            # A suffix's own default value is its default ProgID, and
            # UserChoice is the user's pick: neither is Snipux's to set.
            if key.startswith(r"software\classes\.") and key.count("\\") == 2:
                assert "" not in values, key
            assert "userchoice" not in key

    def test_remove_clears_every_registration_but_the_shared_suffix_keys(
        self, monkeypatch, tmp_path, fake_registry
    ):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        monkeypatch.setattr(shell_link, "create_shortcut", lambda *a, **kw: True)
        other_app = r"Software\Classes\.png\OpenWithProgids"
        with fake_registry.CreateKeyEx(fake_registry.HKEY_CURRENT_USER, other_app) as handle:
            fake_registry.SetValueEx(handle, "Paint.Picture", 0, fake_registry.REG_SZ, "")
        windows.WindowsPlatform().install_desktop_integration()

        windows.WindowsPlatform().remove_desktop_integration()

        leftover = {
            key: values
            for key, values in fake_registry.keys.items()
            if "snipux" in key or any("snipux" in name.lower() for name in values)
        }
        assert leftover == {}
        # Another app's Open with entry on the same suffix is untouched.
        assert fake_registry.value(other_app, "Paint.Picture") == ""

    def test_remove_tidies_away_suffix_keys_left_empty(self, monkeypatch, tmp_path, fake_registry):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        monkeypatch.setattr(shell_link, "create_shortcut", lambda *a, **kw: True)
        kept = r"Software\Classes\.mp4"
        with fake_registry.CreateKeyEx(fake_registry.HKEY_CURRENT_USER, kept) as handle:
            fake_registry.SetValueEx(handle, "", 0, fake_registry.REG_SZ, "VLC.mp4")
        windows.WindowsPlatform().install_desktop_integration()

        windows.WindowsPlatform().remove_desktop_integration()

        assert r"software\classes\.png" not in fake_registry.keys
        assert r"software\classes\.png\openwithprogids" not in fake_registry.keys
        # Another app's default stays, and so does the key holding it.
        assert fake_registry.value(kept, "") == "VLC.mp4"
        assert r"software\classes\.mp4\openwithprogids" not in fake_registry.keys

    def test_remove_deletes_the_editor_shortcut(self, monkeypatch, tmp_path):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        start_menu = tmp_path / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        monkeypatch.setattr(
            shell_link,
            "create_shortcut",
            lambda lnk, target, **kw: lnk.write_bytes(b"lnk") or True,
        )
        windows.WindowsPlatform().install_desktop_integration()
        assert (start_menu / "Snipux Editor.lnk").exists()

        windows.WindowsPlatform().remove_desktop_integration()

        assert not (start_menu / "Snipux Editor.lnk").exists()

    def test_editor_integration_alone_leaves_startup_and_the_app_entry(
        self, monkeypatch, tmp_path, fake_registry
    ):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        created = []
        monkeypatch.setattr(
            shell_link, "create_shortcut", lambda lnk, target, **kw: created.append(lnk.name) or True
        )

        assert windows.WindowsPlatform().install_editor_integration() == 0

        assert created == ["Snipux Editor.lnk"]
        # The .ico is rebuilt from the bundled PNGs, so a redrawn icon reaches
        # the Start menu on upgrade.
        assert folders.icon_path().is_file()
        assert fake_registry.value(
            r"Software\Classes\.png\OpenWithProgids", "Snipux.ImageEditor"
        ) == ""

    def test_remove_with_nothing_registered_is_harmless(self, monkeypatch, tmp_path):
        self._use_tmp_dirs(monkeypatch, tmp_path)

        assert windows.WindowsPlatform().remove_desktop_integration() == 0

    def test_a_registry_failure_does_not_stop_setup(self, monkeypatch, tmp_path, fake_registry, capsys):
        self._use_tmp_dirs(monkeypatch, tmp_path)
        monkeypatch.setattr(shell_link, "create_shortcut", lambda *a, **kw: True)

        def refuse(*args, **kwargs):
            raise PermissionError("denied")

        monkeypatch.setattr(fake_registry, "CreateKeyEx", refuse)

        assert windows.WindowsPlatform().install_desktop_integration() == 0
        assert "could not add Snipux to Open with" in capsys.readouterr().out
