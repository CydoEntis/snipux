"""Shared pytest fixtures and platform-skip helpers.

snipux's one architectural rule is Linux-only (capture grabs the virtual
desktop through X11/Wayland compositor APIs), but the suite itself runs on
whatever the developer is sitting at -- CLAUDE.md is explicit that day-to-day
development happens on Windows and in an Ubuntu VM. A red run that nobody can
trust is worse than no run at all, so a handful of tests that exercise
genuinely OS-specific behaviour (real window activation semantics, named-pipe
timing) are marked with `skip_on_windows` rather than fixed to "pass
everywhere" or silently deleted. That keeps the *reason* for the platform gap
in the suite's own output.

A test whose only platform dependency is *which fallback font this machine
happens to have installed* is a different case, and does not belong behind
`skip_on_windows` -- that is a fact about the box running the suite, not
about the OS family (an earlier version of
`TestTheDestinationMenuFitsItsWidth.test_every_note_fits_without_eliding` in
test_overlay.py assumed otherwise, and was wrong on at least one real Linux
machine). That test instead skips itself at runtime, naming the actual
fallback family it resolved, only once it has confirmed the assertion would
fail for the known cause -- IBM Plex not being vendored (design/fonts/
doesn't exist in this handoff) -- rather than assuming a whole OS one way or
the other.
"""

import contextlib
import os
import shutil
import sys
import time
import warnings
from pathlib import Path

# CLAUDE.md requires this suite to pass headless -- a build machine has no
# display, and neither does an agent's worktree -- so the QPA platform is
# defaulted here rather than left to every caller to prefix.
#
# It is here, and not in the command, because the prefix form is POSIX-only:
# `QT_QPA_PLATFORM=offscreen python -m pytest -q` under cmd.exe fails with
# "'QT_QPA_PLATFORM' is not recognized as an internal or external command",
# 13ms in, having run no tests at all. Moving the assignment into a
# `python -c` one-liner instead only traded that for the shell eating the
# quotes ("SyntaxError: unterminated string literal"). A command with no
# shell syntax in it cannot be got wrong by whichever shell runs it.
#
# `setdefault`, not assignment: an explicitly exported QT_QPA_PLATFORM still
# wins, so a developer can still run the suite against a real display, and
# the documented `QT_QPA_PLATFORM=offscreen python -m pytest -q` keeps
# meaning exactly what it says.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# The offscreen plugin has no windowing system to ask for fonts, so it builds
# its font database from a directory instead. On Linux it finds one through
# fontconfig and the suite measures real glyphs; on Windows there is no
# fontconfig, nothing tells it where to look, and `QFontDatabase.families()`
# comes back *empty*. That does not fail loudly -- QFont resolves to a null
# family, `drawText` paints nothing at all, and `QFontMetrics` reports one
# advance of exactly the pixel size for every character. Assertions about
# text fitting a box then measure a fiction: a 22-character note "advances"
# 242px, and two different countdown numerals grab as byte-identical images
# because neither of them drew a glyph.
#
# Pointing the plugin at the system font directory makes those measurements
# mean on Windows what they already mean on Linux. Guarded by platform
# because on Linux this would *narrow* a working fontconfig database to a
# single directory, which is a regression, not a fix.
#
# setdefault again, so a developer aiming the suite at a vendored font
# directory still wins.
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

# No test may reach the developer's own notifications: Qt's tray puts real
# popups on the desktop even offscreen. Nowhere to connect to is what stops it.
os.environ["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/nonexistent/snipux-tests"

# Settings anywhere but in a temporary folder are an error from here on: see
# `config.store`.
os.environ["SNIPUX_THROWAWAY"] = "1"

# Snipux Pro as it ships, whatever this shell has turned on: a test of the
# locked side sets it for itself (tests/pro_support.py).
os.environ.pop("SNIPUX_PRO_ENFORCE", None)

import gc

import pytest

# English whatever this machine's locale or config says, and before anything
# else is imported: much of the text is translated as its module loads.
# A test of another language sets it and puts English back.
from snipux import i18n

i18n.set_language(i18n.ENGLISH)

from snipux import ffmpeg
from snipux.config import store as config_store
from snipux.marks import session_styles
from snipux.review.toolrail import editor_styles
from snipux import platform as snipux_platform
from snipux.platform import Platform, linux, packages, tesseract_ocr
from snipux.webui.studio import studio
from snipux.winchrome import asking


@pytest.fixture(autouse=True, scope="session")
def _no_garbage_collection_on_other_threads():
    """Python's own collection off for the run, so that it only happens
    between tests, on the main thread (`_collected_between_tests`).

    Left automatic, it runs on whichever thread happens to allocate, and a
    thread that has just started can collect a Qt object an earlier test
    left in a reference cycle. Its destructor then holds Qt's connection
    lock while it waits for the GIL, and the main thread holds the GIL
    while it waits for that lock: the run hangs. Seen on CI, Python 3.12,
    in a test that started a resident.
    """
    gc.disable()
    try:
        yield
    finally:
        gc.enable()


_tests_since_a_full_collection = 0


@pytest.fixture(autouse=True)
def _collected_between_tests():
    """What a test left behind is young, so most of it goes in a quick
    collection; the old generation, which is slow to go through, only every
    hundred tests."""
    global _tests_since_a_full_collection
    yield
    _tests_since_a_full_collection += 1
    if _tests_since_a_full_collection < 100:
        gc.collect(1)
        return
    _tests_since_a_full_collection = 0
    gc.collect()


@pytest.fixture(autouse=True)
def _fresh_tool_styles():
    """Every test starts from the first-run per-tool style.

    `marks.session_styles` outlives every window by design -- the style set
    on one snip is still set on the next -- which within a test run means it
    would also outlive every test, and one test's red pen would be the next
    one's.
    """
    session_styles.reset()
    editor_styles.reset()
    try:
        yield
    finally:
        session_styles.reset()
        editor_styles.reset()


@pytest.fixture(autouse=True)
def _no_real_ffmpeg_probe():
    """The fast Windows recorder asks the system ffmpeg what it can do, on
    a thread, the first time anything wonders. A test never runs a real
    ffmpeg, so by default the answer is that there is none; a test that
    wants another world starts the probe with a finder of its own.

    Not through `monkeypatch`: asking for it here would set it up before a
    test file's own fixtures, and so undo it after them."""
    from snipux.recording.windows.fast import probe

    real_finder = probe.default_finder
    probe.reset()
    probe.default_finder = lambda: probe.Found(None)
    yield
    probe.default_finder = real_finder
    probe.reset()


@pytest.fixture(autouse=True)
def _no_usage_count_sent():
    """No test counts itself at snipux.com: a resident a test starts sends
    the daily count (`snipux.usage`), so by default it fails as if offline.
    A test of the count passes an opener of its own.

    Restored by hand for the reason `_no_real_ffmpeg_probe` gives."""
    from snipux.usage import ping

    def offline(url):
        raise OSError("tests never reach the network")

    real_opener = ping.default_opener
    ping.default_opener = offline
    yield
    ping.default_opener = real_opener


@pytest.fixture(autouse=True)
def _no_motion():
    """The overlay's chrome is where it belongs the moment it is shown. A
    test of the motion itself turns it back on."""
    from snipux.rail import motion

    motion.ENABLED = False
    yield
    motion.ENABLED = False


@pytest.fixture(autouse=True)
def _fresh_design_caches():
    """Icons and resolved fonts are cached for the life of the application,
    which is the life of the whole run here; a test that swaps the font
    database or an icon file must not inherit the previous test's answer."""
    from snipux import design

    design.clear_caches()
    yield
    design.clear_caches()


@pytest.fixture(autouse=True)
def _no_desktop_programs():
    """Every test starts on a machine without the programs that change the
    desktop it runs on. A test that copies a snip otherwise put it on the
    developer's own clipboard, over whatever was there.

    A test that needs one says so, by monkeypatching `shutil.which` again. Not
    through `monkeypatch` itself: asked for this early it would be undone after
    the fixtures below, which check what a test left behind.
    """
    real_which = shutil.which
    missing = {
        "gsettings", "hyprctl", "notify-send", "wl-copy", "xdg-open",
        # KDE's cache of desktop entries, which setup rebuilds on Plasma.
        "kbuildsycoca5", "kbuildsycoca6",
    }

    def which(name, *rest, **named):
        return None if name in missing else real_which(name, *rest, **named)

    shutil.which = which
    try:
        yield
    finally:
        shutil.which = real_which


@pytest.fixture(autouse=True)
def _not_on_plasma():
    """Every test starts off KDE Plasma, whatever desk runs the suite: on one,
    capture, the shortcuts and window mode would all take Plasma's routes. A
    test of those says so by setting `XDG_CURRENT_DESKTOP` itself.

    By hand rather than through `monkeypatch`, for `_no_desktop_programs`'
    reason: asked for this early, it would be undone after fixtures that
    expect it gone, `test_platform.py`'s reload among them.
    """
    names = ("KDE_FULL_SESSION", "KDE_SESSION_VERSION", "XDG_CURRENT_DESKTOP")
    before = {name: os.environ.get(name) for name in names}
    os.environ.pop("KDE_FULL_SESSION", None)
    os.environ.pop("KDE_SESSION_VERSION", None)
    if "kde" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":"):
        del os.environ["XDG_CURRENT_DESKTOP"]
    try:
        yield
    finally:
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


@pytest.fixture(autouse=True)
def _no_recorder_probe():
    """Settings asks which recorder would run, to name the file it writes,
    which on Linux means asking GNOME Shell over D-Bus. Restored by hand for
    the reason `_no_desktop_programs` gives.
    """
    kind = type(snipux_platform.current)
    real = kind.__dict__.get("recording_extension")
    kind.recording_extension = lambda self: "mp4"
    try:
        yield
    finally:
        if real is None:
            del kind.recording_extension
        else:
            kind.recording_extension = real


@pytest.fixture(autouse=True)
def _no_system_ffmpeg():
    """Every test starts on a machine with no system ffmpeg.

    `snipux.ffmpeg.probe()` runs the real binary, which no test may do
    (CODE-STANDARDS.md), and caches the answer for the process -- so an
    unguarded probe would make the suite's result depend on what this
    machine has installed. A test that needs one says what it has, by
    monkeypatching `ffmpeg.probe`.
    """
    ffmpeg._probed = None
    try:
        with _player_ffmpeg_never_answers():
            yield
    finally:
        ffmpeg.reset()


@contextlib.contextmanager
def _player_ffmpeg_never_answers():
    """The player's own questions (`systemffmpeg`: what it encodes with,
    which flags its version takes) get no answer, as from a binary that
    is not there. A test passes `binary="/usr/bin/ffmpeg"` to an export,
    and a machine with one would otherwise answer with whatever it has."""
    from snipux.player.export import systemffmpeg

    cached = (systemffmpeg.system_ffmpeg, systemffmpeg._encoders,
              systemffmpeg.constant_rate_flag, systemffmpeg.graph_file_flag)
    real = systemffmpeg._asked
    systemffmpeg._asked = lambda binary, question: ""
    try:
        yield
    finally:
        systemffmpeg._asked = real
        for function in cached:
            function.cache_clear()


@pytest.fixture(autouse=True)
def _no_cameras():
    """Every test starts on a machine with no camera, and none can open
    one: a test that turned the bubble on would otherwise light up the
    developer's own webcam. A test that needs a camera says what it has, by
    monkeypatching `camera.devices.list_cameras` and `open_session`.

    Restored by hand for the reason `_isolated_config` gives.
    """
    from snipux.camera import devices

    def refuse(camera_id):
        raise AssertionError("a test tried to open a real camera")

    real = devices.list_cameras, devices.open_session
    devices.list_cameras = lambda: []
    devices.open_session = refuse
    try:
        yield
    finally:
        devices.list_cameras, devices.open_session = real


@pytest.fixture(autouse=True)
def _no_microphone():
    """No test opens this machine's microphone for the recording bar's level
    meter. A test of it puts its own `_open` in.

    Restored by hand for the reason `_isolated_config` gives.
    """
    from snipux.app.recorder import level

    real = level._open
    level._open = lambda device_id: None
    try:
        yield
    finally:
        level._open = real


@pytest.fixture(autouse=True)
def _no_system_tesseract():
    """Every test starts on a machine with no system tesseract.

    The same rule as `_no_system_ffmpeg`: on Linux, Hide sensitive is live
    wherever a `tesseract` is on `PATH`, so an overlay built by a test on a
    machine that has one would start the real engine, and the suite would
    answer differently here and on CI. A test that needs one says so, by
    monkeypatching `tesseract_ocr.find_binary` and passing a fake runner.

    Nor a package manager to name in the greyed switch's reason: looking
    for one is a `PATH` search every overlay built here would otherwise
    make, under whatever `sys.platform` its test has faked.

    Restored by hand for the reason `_isolated_config` gives.
    """
    real = tesseract_ocr.find_binary
    tesseract_ocr.find_binary = lambda: None
    packages._manager = None
    try:
        yield
    finally:
        tesseract_ocr.find_binary = real
        tesseract_ocr.reset()


REAL_LINUX_NOTIFY = linux.LinuxPlatform.notify
REAL_LINUX_NOTIFY_WITH_ACTIONS = linux.LinuxPlatform.notify_with_actions


@pytest.fixture(autouse=True)
def _no_desktop_notifications():
    """No test puts a notification on this machine's desktop: a controller
    with no tray, which is every one built headless, reports through them.

    Restored by hand for the reason `_isolated_config` gives.
    """
    linux.LinuxPlatform.notify = Platform.notify
    linux.LinuxPlatform.notify_with_actions = Platform.notify_with_actions
    try:
        yield
    finally:
        linux.LinuxPlatform.notify = REAL_LINUX_NOTIFY
        linux.LinuxPlatform.notify_with_actions = REAL_LINUX_NOTIFY_WITH_ACTIONS


@pytest.fixture(autouse=True)
def _isolated_config(tmp_path):
    """Point every test at a throwaway `config.json`, never this machine's
    real `~/.config/snipux/` (or `%APPDATA%`/`XDG_CONFIG_HOME` equivalent) --
    SNX-126.

    `config.store.default_config_dir()` is the one seam every `load_*`/
    `save_*` helper already funnels through, `config_dir=None` meaning "the
    real location" -- so patching it here, autouse, isolates the whole suite
    in one place rather than requiring every test that happens to build an
    `OverlayWindow`/`Chooser`/`AppController` to remember to mock
    `load_after_capture`/`save_last_region`/etc. itself.
    Before this, a real `~/.config/snipux/config.json` left over from
    actually running snipux was read straight into fresh test overlays, so
    the suite's result depended on how this machine last used the app -- the
    same class of bug SNX-109 fixed for the global hotkey.

    An explicit `config_dir` (test_setup_desktop.py's own `run_setup`/
    `run_remove` calls, or anything passing `tmp_path` directly) is left
    alone -- only the "use the real default" case of `config_dir=None` is
    redirected, to a fresh directory scoped to *this* test's own `tmp_path`
    so no state leaks between tests either.

    Restored by hand in a `finally`, deliberately not via the `monkeypatch`
    fixture: pulling `monkeypatch` into an autouse conftest fixture would
    force it to be instantiated ahead of test-local fixtures that also
    request it (e.g. test_platform.py's `_restore_the_real_platform`,
    which relies on `monkeypatch` having already restored `sys.platform`
    by the time *it* tears down) -- flipping their teardown order relative
    to it and reintroducing exactly the kind of machine/order-dependent
    flakiness this ticket exists to remove.
    """
    fake_dir = tmp_path / "config"
    real_default_config_dir = config_store.default_config_dir
    config_store.default_config_dir = lambda: fake_dir
    try:
        yield
    finally:
        config_store.default_config_dir = real_default_config_dir


@pytest.fixture
def never_touch_the_real_desktop(monkeypatch):
    """For tests that call the real `run_setup`/`run_remove` and the steps
    inside them.

    Every argument such a test does not pass falls back to a real location,
    the GNOME shortcut to whatever gsettings actually has. Nothing about the
    test names says so, which is precisely the problem --
    `run_setup(exec_path=Path("/opt/snipux/..."))` reads as a fixture and is
    in fact a write, straight into the developer's own keybinding, pointing
    it at a path that does not exist. Their shortcut then silently does
    nothing until the next install.sh, which looks exactly like the
    application being broken. It happened twice.

    `shutil.which` returning None for gsettings is the whole guard: every
    gsettings path in setup_desktop checks it first and degrades to a
    reported note, which is behaviour worth exercising anyway. A test that
    genuinely wants gsettings (TestBindGnomeShortcut) monkeypatches
    `which` itself, and that overrides this.
    """
    real_which = shutil.which
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE", raising=False)
    monkeypatch.setattr(
        shutil, "which", lambda name: None if name == "gsettings" else real_which(name)
    )


@pytest.fixture
def gnome_conflict_check(monkeypatch):
    """Every test of Settings builds a `SettingsWindow`/`ConflictBanner`
    against whatever OS actually runs pytest -- forcing
    `HotkeyEventFilter.is_available()` off by default keeps that pinned to
    GNOME's own behaviour (the AC these tests otherwise exist to protect,
    "the Linux behaviour of this window is unchanged") regardless of that
    host, rather than a `SettingsWindow()` on a Windows dev box silently
    starting to probe a real, system-wide hotkey on every construction.
    `test_app.py`'s `TestWindowsHotkeyIntegration` states this the same way,
    explicitly, per test, rather than relying on it -- the handful of tests
    that want the Windows path override it back to `True`.
    """
    from snipux import setup_desktop
    from snipux.platform.windows import HotkeyEventFilter

    monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: False))
    # And off Hyprland, whose own check reads the bindings file: this
    # suite is run on a Hyprland desk as well as on CI, which has none.
    monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: False)


# What a test must never be able to reach: this machine's own home. Read
# before any test runs, so the check in test_setup_desktop.py compares
# against the real one rather than against a fixture's.
REAL_HOME = Path.home()

# `USERPROFILE` is what `Path.home()` reads on Windows.
_HOME_VARIABLES = ("HOME", "USERPROFILE", "XDG_CONFIG_HOME", "XDG_DATA_HOME")


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path_factory):
    """Give every test a home of its own, so nothing it runs can write to
    this machine's.

    `_isolated_config` above covers `config.json` and nothing else.
    Everything else `setup_desktop` writes falls back to the real home
    when a caller passes no directory: the Hyprland bindings
    (`_hyprland_config_dir`), the `.desktop` and autostart entries, the
    icons, `~/Pictures/snipux`. A test that reached one of those by
    accident edited the developer's own desktop -- and one did: with
    `HYPRLAND_INSTANCE_SIGNATURE` set, a run of this suite took the
    Snipux shortcut out of `~/.config/hypr/bindings.lua` and reloaded
    Hyprland. CI has no Hyprland, so it never showed there.

    All three variables, because `XDG_*` unset means "under `$HOME`" and
    set means "here, whatever `$HOME` is". Not `XDG_CACHE_HOME`: nothing
    snipux writes goes there, and fontconfig would rebuild its cache.

    By hand rather than through `monkeypatch`, for the teardown-ordering
    reason `_isolated_config` gives.
    """
    # A folder beside the test's `tmp_path`, not inside it: plenty of tests
    # count what is in theirs.
    home = tmp_path_factory.mktemp("home")
    values = {
        "HOME": home,
        "USERPROFILE": home,
        "XDG_CONFIG_HOME": home / ".config",
        "XDG_DATA_HOME": home / ".local" / "share",
    }
    before = {name: os.environ.get(name) for name in _HOME_VARIABLES}
    for name, value in values.items():
        value.mkdir(parents=True, exist_ok=True)
        os.environ[name] = str(value)
    try:
        yield home
    finally:
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def disconnect_quit_time_unbind() -> None:
    """Take `platform.current.unbind_shortcut` off the application's
    `aboutToQuit`, however many times it was connected.

    `AppController.install_hotkey_listener()` connects it, and the
    `QApplication` is one object for the whole run -- so a test that
    installed the listener left the real unbind waiting on it, and the
    next test anywhere to quit the application ran it. That is how the
    shortcut above was removed: by a recording test that quits mid-stop,
    thousands of tests after the one that made the connection.
    """
    from PySide6.QtCore import QCoreApplication

    from snipux import platform

    application = QCoreApplication.instance()
    if application is None:
        return
    # All: the other shortcuts' unbinds are connected beside the snip one's.
    for name in ("unbind_shortcut", "unbind_record_shortcut", "unbind_history_shortcut"):
        while True:
            # PySide6 answers False, and warns, where there is nothing left.
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                try:
                    if not application.aboutToQuit.disconnect(getattr(platform.current, name)):
                        break
                except (TypeError, RuntimeError):
                    break   # not connected (any more)


@pytest.fixture(autouse=True)
def _no_omarchy_defaults():
    """Every test starts on a machine with no Omarchy default bindings.

    A Hyprland bind is refused when one of Omarchy's own binds already
    holds the key, and those are read from `/usr/share/omarchy`, which an
    Omarchy desk has and CI does not. A test that is about them points
    `DEFAULT_BINDINGS_DIR` at a folder of its own.
    """
    from snipux.setup_desktop import omarchy

    real = omarchy.DEFAULT_BINDINGS_DIR
    omarchy.DEFAULT_BINDINGS_DIR = Path("no-omarchy-bindings-here")
    try:
        yield
    finally:
        omarchy.DEFAULT_BINDINGS_DIR = real


_OPTIONAL_SHORTCUT_STUBS = {
    "bind_record_shortcut": lambda shortcut=None: "",
    "unbind_record_shortcut": lambda: "",
    "holds_record_shortcut": lambda: True,
    "bind_history_shortcut": lambda shortcut=None: "",
    "unbind_history_shortcut": lambda: "",
    "holds_history_shortcut": lambda: True,
    "bind_tool_shortcut": lambda action, shortcut=None: "",
    "unbind_tool_shortcut": lambda action: "",
    "holds_tool_shortcut": lambda action: True,
}


@pytest.fixture(autouse=True)
def _no_real_optional_shortcut():
    """Every test starts with the optional shortcuts' operations inert on
    `platform.current`.

    The controller binds it wherever it binds the snip shortcut -- at
    startup on Windows, on Save in Settings -- and the many
    tests that stub `bind_shortcut` to keep off the real OS were written
    before there was a second one to stub. Left real, each of them would
    make a genuine `RegisterHotKey` on a Windows runner, or write a
    Hyprland bind and reload the compositor on a developer's desk.

    Only the instance `platform.current`: a test of the real thing builds
    its own `LinuxPlatform()`/`WindowsPlatform()`, or sets its own stub over
    this one. By hand rather than through
    `monkeypatch`, for the teardown-ordering reason `_isolated_config`
    gives.
    """
    from snipux import platform

    held = vars(platform.current)
    before = {name: held[name] for name in _OPTIONAL_SHORTCUT_STUBS if name in held}
    held.update(_OPTIONAL_SHORTCUT_STUBS)
    try:
        yield
    finally:
        for name in _OPTIONAL_SHORTCUT_STUBS:
            held.pop(name, None)
        held.update(before)


@pytest.fixture(autouse=True)
def _no_unbind_outlives_its_test():
    try:
        yield
    finally:
        disconnect_quit_time_unbind()


@pytest.fixture(autouse=True)
def _no_window_left_showing():
    """Hide every window a test showed and let go of.

    The collector frees such a window in some later test, and a shown one
    is told it lost the screen as it goes -- by then into widgets whose
    Python half the collector has already emptied, which PySide6 still
    calls. Nothing in snipux lets go of a window it has not closed.
    """
    try:
        yield
    finally:
        from PySide6.QtWidgets import QApplication

        if QApplication.instance() is not None:
            for window in QApplication.topLevelWidgets():
                if window.isVisible():
                    window.hide()


class FakeRegistry:
    """An in-memory stand-in for the slice of `winreg` that
    `platform/windows/` uses, so no test can write this machine's real
    registry and the same tests run on Linux, which has no `winreg` at all.

    `keys` maps a lower-cased key path to its values, as the registry
    treats key names case-insensitively. `DeleteKey` refuses a key with
    subkeys, as the real one does.
    """

    HKEY_CURRENT_USER = "HKCU"
    KEY_WRITE = 0x20006
    KEY_SET_VALUE = 0x0002
    REG_SZ = 1

    def __init__(self):
        self.keys: dict[str, dict[str, object]] = {}

    class _Handle:
        def __init__(self, path):
            self.path = path

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def CreateKeyEx(self, root, path, reserved=0, access=0):
        parts = path.lower().split("\\")
        for depth in range(1, len(parts) + 1):
            self.keys.setdefault("\\".join(parts[:depth]), {})
        return self._Handle(path.lower())

    def OpenKey(self, root, path, reserved=0, access=0):
        if path.lower() not in self.keys:
            raise FileNotFoundError(path)
        return self._Handle(path.lower())

    def QueryInfoKey(self, handle):
        depth = handle.path.count("\\") + 1
        subkeys = sum(
            1
            for key in self.keys
            if key.startswith(handle.path + "\\") and key.count("\\") == depth
        )
        return subkeys, len(self.keys[handle.path]), 0

    def SetValueEx(self, handle, name, reserved, kind, data):
        self.keys[handle.path][name] = data

    def DeleteValue(self, handle, name):
        if name not in self.keys[handle.path]:
            raise FileNotFoundError(name)
        del self.keys[handle.path][name]

    def DeleteKey(self, root, path):
        path = path.lower()
        if path not in self.keys:
            raise FileNotFoundError(path)
        if any(key.startswith(path + "\\") for key in self.keys):
            raise PermissionError(f"{path} has subkeys")
        del self.keys[path]

    def value(self, path, name):
        return self.keys.get(path.lower(), {}).get(name)


@pytest.fixture(autouse=True)
def fake_registry():
    """Every test gets `FakeRegistry` in place of `winreg`, and Explorer is
    never told about an association change. Restored by hand for the same
    reason `_isolated_config` is."""
    from snipux.platform.windows import open_with

    registry = FakeRegistry()
    real_winreg = open_with.winreg
    real_announce = open_with.announce_association_change
    open_with.winreg = registry
    open_with.announce_association_change = lambda: None
    try:
        yield registry
    finally:
        open_with.winreg = real_winreg
        open_with.announce_association_change = real_announce


@pytest.fixture(autouse=True)
def _restore_excepthook():
    """Put `sys.excepthook` back after any test that replaced it.

    Several tests really run `app._become_resident`, which installs the
    crash log as the hook. Left in place it would outlive that test, and
    every later exception inside a Qt handler would become a line in a
    temp-dir log instead of the abort that fails the run -- the suite would
    pass over exactly the class of bug the hook exists to survive.

    Restored by hand rather than through `monkeypatch`, for the teardown
    ordering reason `_isolated_config` gives above.
    """
    hook = sys.excepthook
    try:
        yield
    finally:
        sys.excepthook = hook


@pytest.fixture(autouse=True)
def _no_save_outlives_its_test():
    """Let a background save a test started report back before the next
    test begins.

    `output.save_image_later` answers on the event loop, some milliseconds
    after the overlay that asked has closed. A test that ends first would
    leave that answer to arrive in the middle of a later one -- adding a
    file to its Recent list, or raising a notice it then counts.
    """
    yield
    from PySide6.QtTest import QTest

    from snipux import output

    deadline = time.monotonic() + 10
    while output.saves_in_flight():
        assert time.monotonic() < deadline, "a background save never reported back"
        QTest.qWait(1)


@pytest.fixture(autouse=True)
def _no_copy_outlives_its_test():
    """Let a copy a test made finish its way to `wl-copy` before the next
    test begins, for the reason a background save has to."""
    yield
    from PySide6.QtTest import QTest

    from snipux import output

    deadline = time.monotonic() + 10
    while output.copies_in_flight():
        assert time.monotonic() < deadline, "a copy never finished"
        QTest.qWait(1)


@pytest.fixture(autouse=True)
def _fresh_watermark_session():
    """Start every test with a fresh launch's watermark: off, bottom right,
    70%.

    The stills bar's watermark lasts a session (#69), and in a test run the
    session is every test in the process, so a test that switched it on
    would stamp the exports of every test after it. Looked up rather than
    imported: this module must not be what first imports the overlay.
    """
    try:
        yield
    finally:
        watermarking = sys.modules.get("snipux.overlay.watermarking")
        if watermarking is not None:
            watermarking.watermark_session = watermarking.WatermarkChoice()


@pytest.fixture(autouse=True)
def _fresh_copy_history():
    """Start every test with an empty copy history and no one listening.

    Like the watermark above, the history lasts the process, which in a
    test run is every test -- and the listener is whichever controller was
    built last, which by the next test is one nobody is holding any more.
    """
    try:
        yield
    finally:
        output = sys.modules.get("snipux.output")
        if output is not None:
            output.set_copy_history_listener(None)
            output._copy_history.clear()


# The suite runs under a single shared QApplication per process (each test
# module's own autouse fixture reuses whatever instance already exists), so
# window-activation state leaks across files the same way it would in a real
# session. Windows enforces real OS-level window activation even under the
# offscreen QPA platform; X11/Wayland's offscreen backend does not. A handful
# of hover/cursor tests depend on synthetic QTest.mouseMove events reaching a
# freshly-shown window as the active one, which only holds on the target
# platform.
ON_WINDOWS = sys.platform == "win32"


def skip_on_windows(reason: str):
    """Mark a test as expected to fail on Windows for a platform reason,
    naming that reason, rather than either forcing it green everywhere or
    deleting the coverage it represents on Linux.
    """
    return pytest.mark.skipif(ON_WINDOWS, reason=reason)




def pytest_sessionfinish(session, exitstatus):
    """Empty the clipboard while Python is still here.

    Offscreen, Qt keeps clipboard data in a global of its own that is freed
    by the C library's exit handlers, after Python has gone. A `QMimeData`
    made in Python and still on it then calls back into a finished
    interpreter, and a run that ends with a copy ends in a crash (PySide6).
    """
    from PySide6.QtGui import QGuiApplication

    if QGuiApplication.instance() is not None:
        QGuiApplication.clipboard().clear()


@pytest.fixture(autouse=True)
def everything_is_drawn_by_qt():
    """No test starts Chromium by opening a window or putting up a bar: the
    widgets under the page are what is tested. Those of the page itself run in
    a process of their own.

    Its own patch, as the one below."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SNIPUX_UI", "qt")
        patch.setattr(studio.Studio, "is_hopeless", True)
        yield


@pytest.fixture(autouse=True)
def questions_are_qts_own():
    """A test answers a question by patching QMessageBox. Drawn by the page,
    it would wait for a click that never comes.

    Its own patch: with `monkeypatch`, every test's patches would outlive the
    fixtures of its file."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(asking.webui, "is_available", lambda: False)
        yield


@pytest.fixture(autouse=True)
def the_place_offered_for_an_export_is_taken():
    """The system's window would wait for an answer that never comes.

    Its own patch, as the one above."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            "snipux.player.exporting.ask_where", lambda _window, suggested, _formats: suggested
        )
        yield
