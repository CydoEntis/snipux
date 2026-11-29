"""The console and the launcher on Windows (SNX-100, #52)."""

import ctypes
import importlib
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import snipux
from snipux.platform import windows
from snipux.platform.windows import console, launcher as launcher_module


class TestReattachConsole:
    """SNX-100: `snipux.spec` now builds a windowed exe (no console of its
    own), so `reattach_console()` is what lets a terminal launch
    (`snipux --list-backends` etc.) still see its output, while a launch
    with no console anywhere in its parent chain (Explorer, a Start
    Menu/Startup shortcut) stays silent without crashing the first time
    something calls `print()`.

    `sys.stdout`/`sys.stderr` are restored after every test that lets
    `reattach_console()` actually reassign them -- this suite's own output
    capturing depends on them being the real thing again by the time this
    test returns control to pytest.
    """

    def test_a_non_windows_platform_never_touches_ctypes_windll(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")
        # ctypes.windll is deliberately left unpatched: reaching
        # for it at all off Windows would itself raise, so this only
        # passes if reattach_console() returns before ever getting there.

        console.reattach_console()  # must not raise

    def test_attaches_and_reopens_stdio_when_launched_from_a_terminal(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(
            ctypes,
            "windll",
            SimpleNamespace(kernel32=SimpleNamespace(AttachConsole=lambda pid: 1)),
            raising=False,
        )
        opened = []
        fake_streams = [SimpleNamespace(write=lambda s: None) for _ in range(2)]

        def fake_open(path, mode, **kwargs):
            opened.append(path)
            return fake_streams[len(opened) - 1]

        monkeypatch.setattr("builtins.open", fake_open)
        original_stdout, original_stderr = sys.stdout, sys.stderr
        try:
            console.reattach_console()

            assert opened == ["CONOUT$", "CONOUT$"]
            assert sys.stdout is fake_streams[0]
            assert sys.stderr is fake_streams[1]
        finally:
            sys.stdout, sys.stderr = original_stdout, original_stderr

    def test_redirects_to_devnull_when_no_console_is_available(self, monkeypatch):
        # Explorer or a Start Menu/Startup shortcut: neither of those
        # parents has a console for AttachConsole to find, which is a
        # plain failure distinct from "this process already has one"
        # (ERROR_ACCESS_DENIED, covered below).
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(
            ctypes,
            "windll",
            SimpleNamespace(kernel32=SimpleNamespace(AttachConsole=lambda pid: 0)),
            raising=False,
        )
        monkeypatch.setattr(ctypes, "GetLastError", lambda: 6, raising=False)
        opened = []
        fake_streams = [SimpleNamespace(write=lambda s: None) for _ in range(2)]

        def fake_open(path, mode, **kwargs):
            opened.append(path)
            return fake_streams[len(opened) - 1]

        monkeypatch.setattr("builtins.open", fake_open)
        original_stdout, original_stderr = sys.stdout, sys.stderr
        try:
            console.reattach_console()

            assert opened == [os.devnull, os.devnull]
            assert sys.stdout is fake_streams[0]
            assert sys.stderr is fake_streams[1]
        finally:
            sys.stdout, sys.stderr = original_stdout, original_stderr

    def test_does_nothing_when_this_process_already_has_a_console(self, monkeypatch):
        # python -m snipux / the pip-installed console script: both start
        # with a real, already-working console inherited the ordinary way,
        # so AttachConsole fails with ERROR_ACCESS_DENIED rather than
        # finding nothing -- sys.stdout/stderr must be left alone.
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(
            ctypes,
            "windll",
            SimpleNamespace(kernel32=SimpleNamespace(AttachConsole=lambda pid: 0)),
            raising=False,
        )
        monkeypatch.setattr(ctypes, "GetLastError", lambda: 5, raising=False)
        opened = []
        monkeypatch.setattr(
            "builtins.open", lambda path, mode, **kwargs: opened.append(path)
        )

        console.reattach_console()

        assert opened == []

    def test_a_resident_launch_never_attaches_and_keeps_working_streams(self, monkeypatch):
        # #52: the resident app runs until Quit, and a console it attached
        # itself to would end it when that console closed. AttachConsole
        # raises here, so this only passes if it is never reached; streams
        # that already work (a console python.exe with nothing to hand off
        # to) are left exactly as they were.
        monkeypatch.setattr(sys, "platform", "win32")

        def attach(pid):
            raise AssertionError("AttachConsole was called for a resident launch")

        monkeypatch.setattr(
            ctypes,
            "windll",
            SimpleNamespace(kernel32=SimpleNamespace(AttachConsole=attach)),
            raising=False,
        )
        opened = []
        monkeypatch.setattr(
            "builtins.open", lambda path, mode, **kwargs: opened.append(path)
        )

        console.reattach_console(attach=False)

        assert opened == []

    def test_a_resident_launch_with_no_streams_gets_devnull(self, monkeypatch):
        # pythonw, snipuxw and the windowed build all start with both as
        # None, and the resident app still prints notes on its way up.
        monkeypatch.setattr(sys, "platform", "win32")
        opened = []
        fake_streams = [SimpleNamespace(write=lambda s: None) for _ in range(2)]

        def fake_open(path, mode, **kwargs):
            opened.append(path)
            return fake_streams[len(opened) - 1]

        monkeypatch.setattr("builtins.open", fake_open)
        original_stdout, original_stderr = sys.stdout, sys.stderr
        try:
            sys.stdout, sys.stderr = None, None
            console.reattach_console(attach=False)

            assert opened == [os.devnull, os.devnull]
            assert sys.stdout is fake_streams[0]
            assert sys.stderr is fake_streams[1]
        finally:
            sys.stdout, sys.stderr = original_stdout, original_stderr


class _FakeDistribution:
    """Just what `windowless_launcher()` reads off an
    `importlib.metadata.Distribution`: what it recorded (`files`) and where
    a recorded path lives (`locate_file`). `package_dir` is where it says
    the `snipux` package went; everything else resolves from `site_dir`,
    the way RECORD's `../../Scripts/...` entries do.
    """

    def __init__(self, package_dir, site_dir, files):
        self._package_dir = package_dir
        self._site_dir = site_dir
        self.files = files

    def locate_file(self, path):
        if str(path) == "snipux":
            return self._package_dir
        return self._site_dir / path


class TestWindowlessLauncher:
    """#52: which `snipuxw.exe` a bare `snipux` hands off to, and the Start
    Menu/Startup shortcuts point at. `importlib.metadata.distribution` is
    faked: the question is what this function makes of a RECORD, not what
    the machine running the suite happens to have installed.
    """

    RUNNING_PACKAGE = Path(snipux.__file__).resolve().parent

    def _install(self, monkeypatch, tmp_path, *, package_dir=None):
        """A venv-shaped install: `Lib/site-packages` and a `Scripts` folder
        holding both launchers pip writes, recorded the way pip records them.
        """
        site_dir = tmp_path / "Lib" / "site-packages"
        site_dir.mkdir(parents=True)
        scripts = tmp_path / "Scripts"
        scripts.mkdir()
        (scripts / "snipux.exe").write_bytes(b"MZ")
        launcher = scripts / "snipuxw.exe"
        launcher.write_bytes(b"MZ")
        package_path = importlib.metadata.PackagePath
        distribution = _FakeDistribution(
            package_dir if package_dir is not None else self.RUNNING_PACKAGE,
            site_dir,
            [
                package_path("snipux/__init__.py"),
                package_path("../../Scripts/snipux.exe"),
                package_path("../../Scripts/snipuxw.exe"),
            ],
        )
        monkeypatch.setattr(
            importlib.metadata, "distribution", lambda name: distribution
        )
        return launcher, distribution

    def test_finds_the_windowless_launcher_pip_recorded(self, monkeypatch, tmp_path):
        # snipux.exe is recorded first and exists too. It is the console
        # stub -- the very thing a hand-off exists to get away from.
        launcher, _ = self._install(monkeypatch, tmp_path)

        assert launcher_module.windowless_launcher() == launcher.resolve()

    def test_none_when_the_running_code_is_not_the_installed_copy(self, monkeypatch, tmp_path):
        # `python -m snipux` in a checkout, with a PyPI install on the same
        # machine: handing off would start the release, not the code being
        # worked on.
        self._install(monkeypatch, tmp_path, package_dir=tmp_path / "Lib" / "site-packages" / "snipux")

        assert launcher_module.windowless_launcher() is None

    def test_none_when_snipux_is_not_installed(self, monkeypatch):
        def not_installed(name):
            raise importlib.metadata.PackageNotFoundError(name)

        monkeypatch.setattr(importlib.metadata, "distribution", not_installed)

        assert launcher_module.windowless_launcher() is None

    def test_none_when_the_recorded_launcher_is_gone(self, monkeypatch, tmp_path):
        launcher, _ = self._install(monkeypatch, tmp_path)
        launcher.unlink()

        assert launcher_module.windowless_launcher() is None

    def test_none_when_the_installer_wrote_no_record(self, monkeypatch, tmp_path):
        _, distribution = self._install(monkeypatch, tmp_path)
        distribution.files = None

        assert launcher_module.windowless_launcher() is None

    def test_none_in_a_frozen_build(self, monkeypatch, tmp_path):
        # A lookup that ever answered here could hand the portable exe
        # back to itself, and it would relaunch forever.
        self._install(monkeypatch, tmp_path)
        monkeypatch.setattr(sys, "frozen", True, raising=False)

        assert launcher_module.windowless_launcher() is None


class TestRelaunchWithoutConsole:
    """#52: what a bare `snipux` does on Windows instead of becoming the
    tray app inside the console it was typed into. `Popen` is faked: this
    suite must not start a process, and off Windows `creationflags` would
    be refused anyway.
    """

    LAUNCHER = Path("/python/Scripts/snipuxw.exe")

    def _record_starts(self, monkeypatch):
        started = []
        monkeypatch.setattr(
            subprocess,
            "Popen",
            lambda args, **kwargs: started.append((args, kwargs)) or SimpleNamespace(pid=1),
        )
        return started

    def test_starts_snipuxw_detached_and_says_so(self, monkeypatch):
        monkeypatch.setattr(launcher_module, "windowless_launcher", lambda: self.LAUNCHER)
        started = self._record_starts(monkeypatch)

        assert windows.WindowsPlatform().relaunch_without_console() is True

        [(args, kwargs)] = started
        assert args == [str(self.LAUNCHER)]
        # winbase.h's DETACHED_PROCESS and CREATE_NEW_PROCESS_GROUP, checked
        # against the literal values: a flag one bit off would still start
        # the process and simply not detach it, which no other test sees.
        assert kwargs["creationflags"] == 0x00000008 | 0x00000200

    def test_hands_down_nothing_tied_to_the_terminal(self, monkeypatch):
        # The terminal closing afterwards is what this exists to survive:
        # no handle to its console is passed down, and the resident app does
        # not hold the terminal's working directory for as long as it runs
        # (Windows refuses to delete a folder some process is sitting in).
        monkeypatch.setattr(launcher_module, "windowless_launcher", lambda: self.LAUNCHER)
        started = self._record_starts(monkeypatch)

        windows.WindowsPlatform().relaunch_without_console()

        [(_, kwargs)] = started
        devnull = subprocess.DEVNULL
        assert (kwargs["stdin"], kwargs["stdout"], kwargs["stderr"]) == (devnull, devnull, devnull)
        assert kwargs["cwd"] == str(self.LAUNCHER.parent)

    def test_no_launcher_means_running_in_place(self, monkeypatch):
        monkeypatch.setattr(launcher_module, "windowless_launcher", lambda: None)
        started = self._record_starts(monkeypatch)

        assert windows.WindowsPlatform().relaunch_without_console() is False
        assert started == []

    def test_a_launcher_that_will_not_start_means_running_in_place(self, monkeypatch):
        # A console left open is worse than none, but far better than no
        # Snipux at all.
        monkeypatch.setattr(launcher_module, "windowless_launcher", lambda: self.LAUNCHER)

        def refuse(args, **kwargs):
            raise OSError("access is denied")

        monkeypatch.setattr(subprocess, "Popen", refuse)

        assert windows.WindowsPlatform().relaunch_without_console() is False
