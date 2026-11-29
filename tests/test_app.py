import ctypes
import errno
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import threading
import time
import sys
import tempfile
import weakref
from pathlib import Path
from types import SimpleNamespace

import datetime

import pytest
from PyQt6.QtCore import (
    QCoreApplication,
    QEvent,
    QEventLoop,
    QMargins,
    QMimeData,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    QSizeF,
    Qt,
    QTimer,
    QUrl,
    pyqtSignal,
)
from PyQt6.QtGui import QDesktopServices, QGuiApplication, QImage, qRgb
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from conftest import disconnect_quit_time_unbind, skip_on_windows
from snipux import (
    __version__,
    app,
    handoff,
    history,
    log,
    output,
    platform,
    report,
    setup_desktop,
    updates,
)
from snipux import overlay as overlay_module
from snipux.app import commands, crashlog, delivery, entry, first_launch, registries, resident
from snipux.app import screens as screens_module
from snipux.app.commands import main
from snipux.app.controller import AppController
from snipux.app.crashlog import install_crash_log
from snipux.app.entry import cli, gui
from snipux.app.first_launch import integration_target
from snipux.app.local_socket import QLocalSocketTransport, _cannot_listen_message, _Handlers
from snipux.app.recorder import gif, menus, takes, workers
from snipux.app.recorder.chrome import _STARTING_LABEL
from snipux.app.recorder.landing import finish_recording
from snipux.app.recorder.placement import place_recording_hud, usable_area_for
from snipux.app.recorder.state import ActiveRecording
from snipux.app.recorder.workers import RecorderStopper
from snipux.app.registries import build_default_geometry_provider, build_default_registry
from snipux.app.resident import ensure_qapplication, run_resident_app
from snipux.app.snip import flow as snip_flow
from snipux.app.snip import timing
from snipux.app.transport import ClaimError, Delivery, Transport
from snipux.app.tray import artwork
from snipux.app.tray.artwork import load_app_icon
from snipux.app.tray.clicks import TrayClicks
from snipux.app.update_command import UPDATE_TARGET, run_update
from snipux.capture import (
    HyprlandWindowGeometryProvider,
    XwininfoWindowGeometryProvider,
    BackendRegistry,
    CaptureBackend,
    Frame,
    WindowsWindowGeometryProvider,
    X11WindowGeometryProvider,
)
from snipux.design import tokens
from snipux.editor import EditorWindow
from snipux.flowbars import FlowMenu, RecordingBar
from snipux.output import (
    copy_file_to_clipboard,
    copy_image_to_clipboard,
    copy_text_to_clipboard,
    save_image,
)
from snipux.overlay import GeometryProvider, OverlayWindow, UnsupportedGeometryProvider
from snipux.platform import windows as windows_platform
from snipux.platform.windows import HotkeyEventFilter
from snipux.player import PlayerWindow
from snipux.recording import (
    RecorderRegistry,
    RecordingBackend,
    RecordingError,
    RecordingPartsError,
)
from snipux.settings import SettingsDialog

FILL_COLOR = qRgb(10, 20, 30)


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # QGuiApplication.clipboard() needs a live application instance even
    # when no widget is ever created, and this file must not depend on
    # test_overlay.py having already created one — module-scoped like
    # that file's own fixture, but independent of it.
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication([])
    return instance


@pytest.fixture(autouse=True)
def _assume_setup_already_ran(monkeypatch):
    """Default every test in this file to "a previous launch already ran
    desktop integration" (SNX-95), the same safe state a real second launch
    finds itself in via `setup_desktop.load_setup_complete()`.

    Without this, any test that lets `main(["--snip"])`/`run_resident_app()`
    actually become the resident instance -- TestSnipFlag's `--snip` tests,
    for instance, which build a real (not stubbed) `AppController` -- would
    also reach `AppController.run_first_launch_setup()` for real, which
    writes actual OS state (this developer's own `~/.config/snipux/
    config.json`, `.desktop`/autostart files, a real GNOME/Windows shortcut
    bind). Autouse so that stays true by default everywhere, not just in
    the places already known to need it; `TestRunFirstLaunchSetup` and
    `TestRunResidentApp`'s own first-launch test override this per-test to
    exercise the real "nothing has run yet" branch.
    """
    monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)


@pytest.fixture(autouse=True)
def _assume_updates_checked_today(monkeypatch):
    """Default every test to "the daily update check already ran today",
    the same way `_assume_setup_already_ran` above defaults desktop
    integration to done.

    `main()`/`run_resident_app()` calls `check_for_updates_daily()` on the
    launch that becomes resident, and any test that lets that happen for
    real would make an HTTPS request to GitHub -- answering a different
    question on every run, failing on a machine with no connection, and
    leaving a daemon thread to deliver its reply into a controller the test
    has already finished with. CLAUDE.md: a test must never call the real
    network, and this is the one thing in snipux that can.

    `TestCheckingForUpdates` overrides it to exercise the check itself,
    with an opener of its own.
    """
    monkeypatch.setattr(
        setup_desktop, "load_update_checked_on",
        lambda cd=None: datetime.date.today().isoformat(),
    )


@pytest.fixture(autouse=True)
def _assume_integration_points_here(monkeypatch):
    """Default every test to "the desktop entries already name this build",
    the third of the same family as the two fixtures above.

    `run_first_launch_setup()` re-runs `install_desktop_integration()` when
    the recorded target disagrees with the running one, and
    `_isolated_config` gives every test an empty config -- so without this,
    every test that reaches a resident launch would disagree, and write
    this developer's real Start Menu/autostart entries for whatever
    interpreter pytest happens to be running under. The stale-target tests
    below override it with a target of their own.
    """
    monkeypatch.setattr(
        setup_desktop,
        "load_integration_target",
        lambda cd=None: integration_target(),
    )
    monkeypatch.setattr(
        setup_desktop,
        "load_integration_revision",
        lambda cd=None: setup_desktop.INTEGRATION_REVISION,
    )


@pytest.fixture(autouse=True)
def _windows_land_where_they_are_put(monkeypatch):
    """Default every test here to a desktop that places snipux's own windows
    where it asks -- X11 and Windows -- rather than whatever this machine's
    session type happens to be: a CI runner has none, and would read as
    Wayland-like. The Wayland path is its own tests, which say so
    (`TestRecordingWhereWindowsCannotBePlaced`)."""
    monkeypatch.setattr(platform.current, "places_windows", lambda: True)


@pytest.fixture(autouse=True)
def _recordings_land_in_a_temp_folder(monkeypatch, tmp_path):
    """A stopped recording now lands somewhere real (recording.md ticket
    9's `_land_recording`) -- default that destination to pytest's own
    `tmp_path` rather than this developer's actual `~/Pictures/snipux`,
    the same isolation `_assume_setup_already_ran` above gives
    `run_first_launch_setup`. Tests that care about the landed path
    override this back with their own explicit folder.
    """
    monkeypatch.setattr(setup_desktop, "load_save_folder", lambda cd=None: tmp_path)
    # Recordings have their own folder now (~/Videos/snipux, not the stills
    # ~/Pictures/snipux they used to borrow), so isolating only the stills
    # one would let a landed recording escape into this developer's real
    # home directory.
    monkeypatch.setattr(
        setup_desktop, "load_recording_folder", lambda cd=None: tmp_path
    )


def make_image(size=(20, 10), fill_color=FILL_COLOR) -> QImage:
    image = QImage(*size, QImage.Format.Format_RGB32)
    image.fill(fill_color)
    return image


class FakeBackend(CaptureBackend):
    def __init__(self, backend_name, available, reason=None):
        self._name = backend_name
        self._available = available
        self._reason = reason

    def name(self):
        return self._name

    def is_available(self):
        return self._available

    def unavailable_reason(self):
        return self._reason

    def capture(self):
        raise NotImplementedError


def test_list_backends_reports_name_availability_and_reason(capsys):
    registry = BackendRegistry(
        [
            FakeBackend("qt-native", True),
            FakeBackend("grim", False, reason="not on Wayland"),
        ]
    )

    exit_code = main(["--list-backends"], registry=registry, recorder_registry=RecorderRegistry())

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "qt-native" in out
    assert "available" in out
    assert "grim" in out
    assert "not on Wayland" in out


def test_list_backends_reports_recording_backends_too(capsys):
    # --list-backends used to answer only for capture, so there was no way
    # to ask the tool whether it could record at all on this machine --
    # the one question worth asking on a platform where exactly one
    # recording backend exists and it is the whole feature.
    registry = BackendRegistry([FakeBackend("win32-gdi", True)])
    recorder_registry = RecorderRegistry(
        [
            FakeBackend("qt-native", True),
            FakeBackend("gnome-screencast", False, reason="not on GNOME"),
        ]
    )

    exit_code = main(
        ["--list-backends"], registry=registry, recorder_registry=recorder_registry
    )

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "capture backends:" in out
    assert "win32-gdi" in out
    assert "recording backends:" in out
    assert "gnome-screencast" in out
    assert "not on GNOME" in out


def test_list_backends_says_so_when_nothing_can_record(capsys):
    # The empty-recording-registry case is the one a user on non-GNOME
    # Linux actually hits, and it must not print a bare heading with
    # nothing under it.
    exit_code = main(
        ["--list-backends"],
        registry=BackendRegistry([FakeBackend("grim", True)]),
        recorder_registry=RecorderRegistry(),
    )

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "recording backends:" in out
    assert "no backends registered" in out


def test_list_backends_on_empty_registry_reports_none_registered(capsys):
    registry = BackendRegistry()

    # An empty recorder registry too: left out, `main` builds the real one,
    # and on a GNOME desk that probes the live session bus's screencast.
    exit_code = main(["--list-backends"], registry=registry, recorder_registry=RecorderRegistry())

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "no backends registered" in out


def test_no_arguments_prints_usage_mentioning_list_backends(capsys):
    registry = BackendRegistry()

    exit_code = main([], registry=registry)

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "--list-backends" in out


class TestBuildDefaultRegistry:
    """SNX-86: `build_default_registry()` no longer branches on session type
    itself -- it asks `platform.current.build_capture_registry()`. The
    session-type-driven Wayland/X11/both selection this used to do directly
    is now `capture.build_linux_registry()`'s own behaviour (what
    `platform.linux.LinuxPlatform.build_capture_registry()` forwards to),
    covered by `TestBuildLinuxRegistry` in test_capture.py -- this only
    needs to prove the delegation happens.
    """

    def test_delegates_to_the_current_platforms_build_capture_registry(self, monkeypatch):
        sentinel = BackendRegistry([FakeBackend("sentinel", True)])
        monkeypatch.setattr(
            platform.current, "build_capture_registry", lambda: sentinel
        )

        assert build_default_registry() is sentinel


class TestBuildDefaultGeometryProvider:
    # Every test below runs on whatever OS actually hosts the test suite
    # (this repo's own CI runs both Windows and an Ubuntu VM, per
    # CLAUDE.md), so `WindowsWindowGeometryProvider`'s *real*
    # `is_available()` -- a bare `sys.platform == "win32"` check, no
    # monkeypatching required to make it answer True on an actual Windows
    # host -- would otherwise win the X11/Xwininfo tests below out from
    # under them whenever the suite happens to run on Windows. Forcing it
    # unavailable here is what keeps those tests' verdicts about X11/xwininfo
    # priority, not about which OS happened to run them.
    @pytest.fixture(autouse=True)
    def _force_hyprland_provider_unavailable(self, monkeypatch):
        class NoHyprland(HyprlandWindowGeometryProvider):
            def is_available(self):
                return False

        monkeypatch.setattr(registries, "HyprlandWindowGeometryProvider", NoHyprland)

    def _force_windows_provider_unavailable(self, monkeypatch):
        class NoWindows(WindowsWindowGeometryProvider):
            def is_available(self):
                return False

        monkeypatch.setattr(registries, "WindowsWindowGeometryProvider", NoWindows)

    def test_returns_x11_window_geometry_provider_when_it_reports_available(
        self, monkeypatch
    ):
        # A fake subclass, not a monkeypatched detect_session_type/wmctrl
        # pair: X11WindowGeometryProvider.is_available() already has its
        # own tests in test_capture.py, so this only needs to prove
        # build_default_geometry_provider() *uses* that verdict, not
        # re-derive it.
        class AvailableProvider(X11WindowGeometryProvider):
            def is_available(self):
                return True

        monkeypatch.setattr(registries, "X11WindowGeometryProvider", AvailableProvider)

        provider = build_default_geometry_provider()

        assert isinstance(provider, AvailableProvider)

    def test_falls_back_to_xwininfo_when_wmctrl_is_missing(self, monkeypatch):
        # The reported bug: wmctrl is not installed by default on Ubuntu, so
        # Window mode silently reverted to Region on a stock desktop.
        class NoWmctrl(X11WindowGeometryProvider):
            def is_available(self):
                return False

        class HasXwininfo(XwininfoWindowGeometryProvider):
            def is_available(self):
                return True

        monkeypatch.setattr(registries, "X11WindowGeometryProvider", NoWmctrl)
        monkeypatch.setattr(registries, "XwininfoWindowGeometryProvider", HasXwininfo)

        assert isinstance(build_default_geometry_provider(), HasXwininfo)

    def test_falls_back_to_windows_when_neither_x11_tool_is_available(
        self, monkeypatch
    ):
        # SNX-90: a win32 host has no wmctrl/xwininfo at all, but it isn't
        # stuck with UnsupportedGeometryProvider the way a bare Wayland
        # session is -- EnumWindows can always answer there.
        class NoWmctrl(X11WindowGeometryProvider):
            def is_available(self):
                return False

        class NoXwininfo(XwininfoWindowGeometryProvider):
            def is_available(self):
                return False

        class AvailableWindows(WindowsWindowGeometryProvider):
            def is_available(self):
                return True

        monkeypatch.setattr(registries, "X11WindowGeometryProvider", NoWmctrl)
        monkeypatch.setattr(registries, "XwininfoWindowGeometryProvider", NoXwininfo)
        monkeypatch.setattr(registries, "WindowsWindowGeometryProvider", AvailableWindows)

        provider = build_default_geometry_provider()

        assert isinstance(provider, AvailableWindows)

    def test_returns_unsupported_geometry_provider_when_none_is_available(
        self, monkeypatch
    ):
        # Wayland, or an X11 session with neither tool and not on Windows
        # either: window mode degrades to plain rectangle dragging rather
        # than pretending to work.
        class UnavailableProvider(X11WindowGeometryProvider):
            def is_available(self):
                return False

        class NoXwininfo(XwininfoWindowGeometryProvider):
            def is_available(self):
                return False

        monkeypatch.setattr(registries, "XwininfoWindowGeometryProvider", NoXwininfo)
        monkeypatch.setattr(registries, "X11WindowGeometryProvider", UnavailableProvider)
        self._force_windows_provider_unavailable(monkeypatch)

        provider = build_default_geometry_provider()

        assert isinstance(provider, UnsupportedGeometryProvider)


def test_main_does_not_require_a_display():
    # Guards against snipux.app accidentally importing something that
    # needs a live QApplication at import time; run under
    # QT_QPA_PLATFORM=offscreen like the rest of the suite.
    exit_code = main(
        ["--list-backends"], registry=BackendRegistry(), recorder_registry=RecorderRegistry()
    )
    assert exit_code == 0


class TestLoadAppIcon:
    """SNX-81: `AppController._build_icon`'s old drawn-placeholder `QIcon`
    is now `load_app_icon()`, loading the vendored `design/logo/
    snipux-<size>.png` files instead.
    """

    def test_uses_the_vendored_artwork(self):
        icon = load_app_icon()

        assert not icon.isNull()

    def test_every_vendored_logo_size_is_added(self):
        # Exercises the real, checked-in assets (not a synthetic fixture)
        # so a corrupt or renamed logo size fails a test instead of only
        # surfacing as a blurry tray icon at runtime.
        expected_sizes = set()
        for path in artwork._LOGO_DIR.glob("snipux-*.png"):
            match = re.fullmatch(r"snipux-(\d+)\.png", path.name)
            if match:
                size = int(match.group(1))
                expected_sizes.add(QSize(size, size))
        assert expected_sizes, "expected at least one vendored logo size"

        icon = load_app_icon()

        assert set(icon.availableSizes()) == expected_sizes

    def test_falls_back_to_a_placeholder_when_the_logo_directory_is_missing(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(artwork, "_LOGO_DIR", tmp_path / "no-such-dir")

        icon = load_app_icon()  # must not raise

        assert not icon.isNull()

    def test_falls_back_to_a_placeholder_when_every_vendored_file_is_corrupt(
        self, monkeypatch, tmp_path
    ):
        (tmp_path / "snipux-32.png").write_bytes(b"not a real png")
        monkeypatch.setattr(artwork, "_LOGO_DIR", tmp_path)

        icon = load_app_icon()  # must not raise

        assert not icon.isNull()


class TestTheClipboardIsSettledBeforeTheOverlayCloses:
    """Every copy is followed at once by the overlay closing. On Wayland the
    compositor only takes a selection from the focused client, and Qt hands
    it over asynchronously -- measured on GNOME 46, Enter toasted "Copied"
    and left the clipboard as it was. Each copy ends with a round trip."""

    @staticmethod
    def _recording(monkeypatch):
        from snipux import output

        events = []
        real = QGuiApplication

        class Recorded:
            @staticmethod
            def clipboard():
                events.append("set")
                return real.clipboard()

            @staticmethod
            def sync():
                events.append("sync")

        monkeypatch.setattr(output, "QGuiApplication", Recorded)
        monkeypatch.setattr(output.shutil, "which", lambda binary: None)
        return output, events

    def test_an_image(self, monkeypatch):
        output, events = self._recording(monkeypatch)

        output.copy_image_to_clipboard(make_image())

        assert events == ["set", "sync"]

    def test_text(self, monkeypatch):
        output, events = self._recording(monkeypatch)

        output.copy_text_to_clipboard("words")

        assert events == ["set", "sync"]

    def test_a_file(self, monkeypatch, tmp_path):
        output, events = self._recording(monkeypatch)

        output.copy_file_to_clipboard(tmp_path / "rec.webm")

        assert events == ["set", "sync"]


def _copy_kept() -> None:
    """Let a copy finish its way to `wl-copy`, which is a worker's job."""
    deadline = time.monotonic() + 10
    while output.copies_in_flight():
        assert time.monotonic() < deadline, "the copy never finished"
        QTest.qWait(1)


class TestCopyImageToClipboard:
    def test_always_places_the_image_on_the_qt_clipboard(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda binary: None)
        image = make_image()

        copy_image_to_clipboard(image)
        _copy_kept()

        assert QGuiApplication.clipboard().image() == image

    def test_pipes_to_wl_copy_when_present_on_path(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda binary: f"/usr/bin/{binary}")
        calls = []

        def fake_run(argv, input=None, check=None, timeout=None):
            calls.append((argv, input))

        monkeypatch.setattr(subprocess, "run", fake_run)
        image = make_image(fill_color=qRgb(1, 2, 3))

        copy_image_to_clipboard(image)
        _copy_kept()

        assert len(calls) == 1
        argv, piped_bytes = calls[0]
        assert argv == ["wl-copy", "--type", "image/png"]
        # Sample pixel colors rather than asserting whole-image equality:
        # QImage.__eq__ also compares format, and a PNG round trip isn't
        # guaranteed to hand back the exact same format as the RGB32
        # source on every Qt build. Matches the sampling convention used
        # throughout test_overlay.py.
        round_tripped = QImage()
        assert round_tripped.loadFromData(piped_bytes)
        assert round_tripped.size() == image.size()
        assert round_tripped.pixelColor(0, 0) == image.pixelColor(0, 0)
        assert round_tripped.pixelColor(
            image.width() - 1, image.height() - 1
        ) == image.pixelColor(image.width() - 1, image.height() - 1)

    def test_does_not_raise_and_falls_back_to_qt_clipboard_when_wl_copy_absent(
        self, monkeypatch
    ):
        monkeypatch.setattr(shutil, "which", lambda binary: None)
        calls = []
        monkeypatch.setattr(
            subprocess, "run", lambda *a, **k: calls.append((a, k))
        )
        image = make_image(fill_color=qRgb(4, 5, 6))

        copy_image_to_clipboard(image)  # must not raise
        _copy_kept()

        assert calls == []
        assert QGuiApplication.clipboard().image() == image

    def test_does_not_raise_when_wl_copy_binary_vanishes_before_running(self, monkeypatch):
        # A TOCTOU race: shutil.which found it, but the run itself fails.
        monkeypatch.setattr(shutil, "which", lambda binary: f"/usr/bin/{binary}")

        def raising_run(*args, **kwargs):
            raise FileNotFoundError("wl-copy")

        monkeypatch.setattr(subprocess, "run", raising_run)
        image = make_image()

        copy_image_to_clipboard(image)  # must not raise
        _copy_kept()

        assert QGuiApplication.clipboard().image() == image


class TestCopyTextToClipboard:
    def test_always_places_the_text_on_the_qt_clipboard(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda binary: None)

        copy_text_to_clipboard("Hello, world.")
        _copy_kept()

        assert QGuiApplication.clipboard().text() == "Hello, world."

    def test_pipes_to_wl_copy_when_present_on_path(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda binary: f"/usr/bin/{binary}")
        calls = []

        def fake_run(argv, input=None, check=None, timeout=None):
            calls.append((argv, input))

        monkeypatch.setattr(subprocess, "run", fake_run)

        copy_text_to_clipboard("Hello, world.")
        _copy_kept()

        assert calls == [(["wl-copy", "--type", "text/plain"], b"Hello, world.")]

    def test_does_not_raise_and_falls_back_to_qt_clipboard_when_wl_copy_absent(
        self, monkeypatch
    ):
        monkeypatch.setattr(shutil, "which", lambda binary: None)
        calls = []
        monkeypatch.setattr(
            subprocess, "run", lambda *a, **k: calls.append((a, k))
        )

        copy_text_to_clipboard("Second line.")  # must not raise
        _copy_kept()

        assert calls == []
        assert QGuiApplication.clipboard().text() == "Second line."

    def test_does_not_raise_when_wl_copy_binary_vanishes_before_running(self, monkeypatch):
        # A TOCTOU race: shutil.which found it, but the run itself fails.
        monkeypatch.setattr(shutil, "which", lambda binary: f"/usr/bin/{binary}")

        def raising_run(*args, **kwargs):
            raise FileNotFoundError("wl-copy")

        monkeypatch.setattr(subprocess, "run", raising_run)

        copy_text_to_clipboard("Still here.")  # must not raise
        _copy_kept()

        assert QGuiApplication.clipboard().text() == "Still here."


class TestCopyFileToClipboard:
    """These tests prove the shape of the `QMimeData` this code builds on
    an offscreen Qt clipboard (right URLs, right GNOME flavour, right bytes
    piped to `wl-copy`). They cannot prove a real Nautilus/Explorer/Slack
    window actually paints a file icon -- per docs/design/recording.md,
    that half needs a human on a real GNOME session and a real Windows box.
    """

    def test_puts_a_file_url_on_the_qt_clipboard(self, monkeypatch, tmp_path):
        monkeypatch.setattr(shutil, "which", lambda binary: None)
        path = tmp_path / "clip.mp4"
        path.write_bytes(b"fake video bytes")

        copy_file_to_clipboard(path)
        _copy_kept()

        urls = QGuiApplication.clipboard().mimeData().urls()
        assert urls == [QUrl.fromLocalFile(str(path))]

    def test_sets_the_gnome_special_flavour_alongside_the_url_list(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(shutil, "which", lambda binary: None)
        # A space in the directory name is what forces percent-encoding,
        # and it is not a corner case: the default filename pattern
        # ("Screenshot from %Y-%m-%d %H-%M-%S") always contains spaces, so
        # every recording copied to the clipboard goes through this.
        directory = tmp_path / "a b"
        directory.mkdir()
        path = directory / "clip.mp4"
        path.write_bytes(b"fake video bytes")

        copy_file_to_clipboard(path)
        _copy_kept()

        mime = QGuiApplication.clipboard().mimeData()
        payload = bytes(mime.data("x-special/gnome-copied-files").data())
        operation, _, uri = payload.partition(b"\n")

        assert operation == b"copy"
        # Spelled out rather than recomputed through the same QUrl call the
        # implementation makes. Asserting `toString()` against `toString()`
        # is exactly what let the unescaped form ship: the test agreed with
        # the bug. A URI with a raw space in it is not a URI.
        assert b" " not in uri
        assert uri.endswith(b"/a%20b/clip.mp4")
        # Both flavours ride on one QMimeData and must name the same file
        # the same way.
        assert uri == bytes(mime.urls()[0].toEncoded())

    def test_pipes_the_uri_list_to_wl_copy_when_present_on_path(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(shutil, "which", lambda binary: f"/usr/bin/{binary}")
        calls = []

        def fake_run(argv, input=None, check=None, timeout=None):
            calls.append((argv, input))

        monkeypatch.setattr(subprocess, "run", fake_run)
        directory = tmp_path / "a b"
        directory.mkdir()
        path = directory / "clip.mp4"
        path.write_bytes(b"fake video bytes")

        copy_file_to_clipboard(path)
        _copy_kept()

        assert len(calls) == 1
        argv, piped_bytes = calls[0]
        assert argv == ["wl-copy", "--type", "text/uri-list"]
        # Same rule as the GNOME flavour, and spelled out for the same
        # reason -- text/uri-list carries URIs, so this one is escaped too.
        assert b" " not in piped_bytes
        assert piped_bytes.endswith(b"/a%20b/clip.mp4\n")

    def test_does_not_raise_when_wl_copy_binary_vanishes_before_running(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(shutil, "which", lambda binary: f"/usr/bin/{binary}")

        def raising_run(*args, **kwargs):
            raise FileNotFoundError("wl-copy")

        monkeypatch.setattr(subprocess, "run", raising_run)
        path = tmp_path / "clip.mp4"
        path.write_bytes(b"fake video bytes")

        copy_file_to_clipboard(path)  # must not raise
        _copy_kept()

        urls = QGuiApplication.clipboard().mimeData().urls()
        assert urls == [QUrl.fromLocalFile(str(path))]

    def test_does_not_raise_and_falls_back_to_qt_clipboard_when_wl_copy_absent(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(shutil, "which", lambda binary: None)
        calls = []
        monkeypatch.setattr(
            subprocess, "run", lambda *a, **k: calls.append((a, k))
        )
        path = tmp_path / "clip.mp4"
        path.write_bytes(b"fake video bytes")

        copy_file_to_clipboard(path)  # must not raise
        _copy_kept()

        assert calls == []
        urls = QGuiApplication.clipboard().mimeData().urls()
        assert urls == [QUrl.fromLocalFile(str(path))]


class TestFinishRecording:
    """As with `TestCopyFileToClipboard`, these prove the clipboard/no-op
    dispatch this code performs, not that a human sees a pasted file on a
    real desktop -- see that class's docstring.
    """

    def test_instant_copies_the_finished_file_to_the_clipboard(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(shutil, "which", lambda binary: None)
        path = tmp_path / "clip.mp4"
        path.write_bytes(b"fake video bytes")

        finish_recording(path, "instant")

        urls = QGuiApplication.clipboard().mimeData().urls()
        assert urls == [QUrl.fromLocalFile(str(path))]

    def test_save_does_not_touch_the_clipboard(self, tmp_path):
        sentinel = QMimeData()
        sentinel.setText("sentinel")
        QGuiApplication.clipboard().setMimeData(sentinel)
        path = tmp_path / "clip.mp4"
        path.write_bytes(b"fake video bytes")

        finish_recording(path, "save")

        assert QGuiApplication.clipboard().mimeData().text() == "sentinel"


class TestSaveImage:
    def test_writes_into_the_given_directory_and_returns_the_path(self, tmp_path):
        image = make_image()

        path = save_image(image, tmp_path)

        assert path.parent == tmp_path
        assert path.exists()
        assert QImage(str(path)) == image

    def test_default_filename_derives_from_current_date_and_time(self, tmp_path):
        image = make_image()

        path = save_image(image, tmp_path)

        assert re.fullmatch(r"Screenshot from \d{4}-\d{2}-\d{2} \d{2}-\d{2}-\d{2}\.png", path.name)

    def test_default_directory_is_pictures_under_home_and_is_created(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        image = make_image()

        path = save_image(image)

        assert path.parent == tmp_path / "Pictures"
        assert path.exists()


class FakeTransport(Transport):
    """In-memory `Transport`: no real sockets. Two instances wrapping the
    same mutable `state` dict model "first launch, then a second launch
    while the first is still resident" without spinning up a second
    process.
    """

    def __init__(self, state: dict):
        self._state = state

    def try_claim(self) -> bool:
        if self._state["claimed"]:
            return False
        self._state["claimed"] = True
        return True

    def send_snip_request(self) -> None:
        self._state["forwarded_requests"] += 1
        primary_on_request = self._state["primary_on_request"]
        if primary_on_request is not None:
            primary_on_request()

    def send_settings_request(self) -> None:
        self._state["forwarded_settings_requests"] += 1
        primary_on_settings_request = self._state["primary_on_settings_request"]
        if primary_on_settings_request is not None:
            primary_on_settings_request()

    def send_open_request(self, path: Path) -> "Delivery":
        self._state["forwarded_open_paths"].append(path)
        primary_on_open_request = self._state["primary_on_open_request"]
        if primary_on_open_request is not None:
            primary_on_open_request(path)
        return self._state["acknowledges"]

    def send_editor_request(self, editor: str) -> "Delivery":
        self._state["forwarded_editor_requests"].append(editor)
        primary_on_editor_request = self._state["primary_on_editor_request"]
        if primary_on_editor_request is not None:
            primary_on_editor_request(editor)
        return self._state["acknowledges"]

    def send_history_request(self) -> "Delivery":
        return self._forward("primary_on_history_request")

    def send_quit_request(self) -> "Delivery":
        return self._forward("primary_on_quit_request")

    def _forward(self, handler) -> "Delivery":
        if not self._state["claimed"]:
            return Delivery.UNREACHABLE
        if self._state[handler] is not None:
            self._state[handler]()
        return self._state["acknowledges"]

    def listen(
        self, on_request, on_settings_request, on_open_request, on_editor_request,
        on_history_request=None, on_quit_request=None,
    ) -> None:
        self._state["primary_on_history_request"] = on_history_request
        self._state["primary_on_quit_request"] = on_quit_request
        self._state["primary_on_request"] = on_request
        self._state["primary_on_settings_request"] = on_settings_request
        self._state["primary_on_open_request"] = on_open_request
        self._state["primary_on_editor_request"] = on_editor_request


def make_transport_state() -> dict:
    return {
        "claimed": False,
        "forwarded_requests": 0,
        "forwarded_settings_requests": 0,
        "forwarded_open_paths": [],
        "forwarded_editor_requests": [],
        # Delivery.IGNORED models a resident from before the editors.
        "acknowledges": Delivery.ACKNOWLEDGED,
        "primary_on_request": None,
        "primary_on_history_request": None,
        "primary_on_quit_request": None,
        "primary_on_settings_request": None,
        "primary_on_open_request": None,
        "primary_on_editor_request": None,
    }


class TestSnipFlag:
    def test_forwards_to_an_already_running_instance(self):
        state = make_transport_state()
        state["claimed"] = True  # simulates a resident instance already running

        exit_code = main(["--snip"], transport=FakeTransport(state))

        assert exit_code == 0
        assert state["forwarded_requests"] == 1

    def test_starts_a_resident_instance_and_shows_the_overlay_when_nothing_is_running(
        self, monkeypatch
    ):
        # Per SNX-53: install.sh binds this flag to a GNOME keybinding, and
        # nothing else ever starts a resident instance (no autostart entry),
        # so refusing here left the key dead on a fresh install and dead
        # again after every reboot -- the flag itself must now become the
        # resident instance instead of just erroring out.
        #
        # QApplication.exec is monkeypatched for the same reason
        # TestRunResidentApp's tests do: this file's qapp fixture shares one
        # real QApplication across the whole module, so actually blocking
        # in .exec() here would hang every test that runs after this one.
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        state = make_transport_state()  # fresh: nothing resident yet

        try:
            exit_code = main(
                ["--snip"], registry=registry, transport=FakeTransport(state)
            )

            assert exit_code == 0
            assert state["forwarded_requests"] == 0
            assert len(created) == 1
            # It stayed resident rather than a one-shot: a listener is now
            # registered, so the *next* press is forwarded to it rather than
            # this whole dance repeating and racing a second instance.
            assert state["primary_on_request"] is not None
            # And the overlay opened immediately -- the whole point of
            # pressing the key -- rather than only reaching an idle tray
            # icon that a Snip request would still have to be forwarded to.
            assert isinstance(created[0].overlay.window, OverlayWindow)
        finally:
            if created and created[0].overlay.window is not None:
                created[0].overlay.window.close()
            if created:
                created[0].tray.qt.hide()

    def test_reports_a_failed_capture_through_the_tray_rather_than_exiting_silently(
        self, monkeypatch
    ):
        # AC: "--snip still reports a real failure to capture rather than
        # exiting silently" -- becoming resident must not turn a genuine
        # capture failure into something indistinguishable from the key
        # doing nothing.
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        # Forces the "tray exists" branch regardless of the machine running
        # the tests (see the equivalent note on
        # test_failed_capture_reports_it_through_the_tray_icon above); the
        # no-tray fallback for this same failure path is covered separately
        # by TestNoSystemTray below.
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        # This goes through main() -> _become_resident(), which really
        # calls install_hotkey_listener() -- a genuine RegisterHotKey
        # against the OS on Windows. Left unmocked, that call's own success
        # or failure (e.g. "already in use by another application" if a
        # real Snipux -- or a previous, still-registered test run -- holds
        # the key) shows up as a second, unrelated tray message and makes
        # this test's outcome depend on what else is running on the
        # machine. Stubbing bind_shortcut() to a routine success (see
        # TestInstallHotkeyListener's own tests for this same pattern)
        # keeps this test about the capture-failure message alone.
        monkeypatch.setattr(
            platform.current,
            "bind_shortcut",
            lambda shortcut=None: "Bound Control+Alt+S to start a snip.",
        )
        monkeypatch.setattr(
            platform.current, "registered_shortcut", "Control+Alt+S", raising=False
        )
        calls = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: calls.append((title, message)),
        )
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)
        registry = BackendRegistry([FailingCaptureBackend()])
        state = make_transport_state()  # fresh: nothing resident yet

        try:
            exit_code = main(
                ["--snip"], registry=registry, transport=FakeTransport(state)
            )

            assert exit_code == 0
            assert len(calls) == 1
            assert "capture failed" in calls[0][1]
            assert created[0].overlay.window is None
        finally:
            if created:
                created[0].tray.qt.hide()

    def test_mutually_exclusive_with_list_backends(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--snip", "--list-backends"])

        assert excinfo.value.code != 0


class TestClickingTheTrayIcon:
    """Nothing listened to the icon itself before, so clicking it did
    nothing -- and the menu's Settings item is a right-click plus a click
    away. One click opens the history panel; two open Settings."""

    def _clicks(self):
        opened = []
        clicks = TrayClicks()
        clicks.doubleClicked.connect(lambda: opened.append("settings"))
        clicks.clicked.connect(lambda: opened.append("history"))
        return clicks, opened

    def _wait_out_double_click(self):
        QTest.qWait(QGuiApplication.styleHints().mouseDoubleClickInterval() + 50)

    def test_a_click_opens_history_once_it_is_not_a_double_click(self):
        clicks, opened = self._clicks()

        clicks.on_activated(QSystemTrayIcon.ActivationReason.Trigger)
        assert opened == []
        self._wait_out_double_click()

        assert opened == ["history"]

    def test_a_double_click_opens_settings_and_not_history(self):
        # How Windows reports it: Trigger for the first click, then
        # DoubleClick.
        clicks, opened = self._clicks()

        clicks.on_activated(QSystemTrayIcon.ActivationReason.Trigger)
        clicks.on_activated(QSystemTrayIcon.ActivationReason.DoubleClick)
        self._wait_out_double_click()

        assert opened == ["settings"]

    @pytest.mark.parametrize("reason", [
        QSystemTrayIcon.ActivationReason.Context,       # the right-click menu
        QSystemTrayIcon.ActivationReason.MiddleClick,   # paste, on X11
        QSystemTrayIcon.ActivationReason.Unknown,
    ])
    def test_other_gestures_are_left_alone(self, reason):
        clicks, opened = self._clicks()

        clicks.on_activated(reason)

        assert opened == []

    def test_the_real_tray_icon_is_wired_to_it(self, monkeypatch):
        # The connection itself, which testing the handler alone would miss.
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])

        try:
            main(["--settings"], registry=registry, transport=FakeTransport(make_transport_state()))
            controller = created[0]
            controller.settings.dialog.close()
            controller.settings.dialog = None

            controller.tray.qt.activated.emit(QSystemTrayIcon.ActivationReason.DoubleClick)

            assert isinstance(controller.settings.dialog, SettingsDialog)
        finally:
            if created and created[0].settings.dialog is not None:
                created[0].settings.dialog.close()
            if created:
                created[0].tray.qt.hide()


class TestSettingsFlag:
    """SNX-78: `--settings` follows the same forward-or-become-resident
    shape `TestSnipFlag` above already covers for `--snip`, and for the
    same reason -- it is the way in on a machine with no tray icon to
    click "Settings..." on (stock GNOME without the AppIndicator
    extension).
    """

    def test_forwards_to_an_already_running_instance(self):
        state = make_transport_state()
        state["claimed"] = True  # simulates a resident instance already running

        exit_code = main(["--settings"], transport=FakeTransport(state))

        assert exit_code == 0
        assert state["forwarded_settings_requests"] == 1
        # The *settings* request forwarded, never a snip -- a machine with
        # no tray asking to configure snipux must not also take a capture.
        assert state["forwarded_requests"] == 0

    def test_starts_a_resident_instance_and_opens_settings_when_nothing_is_running(
        self, monkeypatch
    ):
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        state = make_transport_state()  # fresh: nothing resident yet

        try:
            exit_code = main(
                ["--settings"], registry=registry, transport=FakeTransport(state)
            )

            assert exit_code == 0
            assert state["forwarded_settings_requests"] == 0
            assert len(created) == 1
            # Stayed resident, same as --snip's own equivalent test -- the
            # *next* --settings (or --snip) is forwarded to it rather than
            # this whole dance repeating and racing a second instance.
            assert state["primary_on_settings_request"] is not None
            # And Settings opened immediately, the whole point of running
            # the flag, rather than only reaching an idle tray a Settings
            # request would still have to be forwarded to.
            assert isinstance(created[0].settings.dialog, SettingsDialog)
            # No overlay: --settings must not also start a capture.
            assert created[0].overlay.window is None
        finally:
            if created and created[0].settings.dialog is not None:
                created[0].settings.dialog.close()
            if created:
                created[0].tray.qt.hide()

    def test_mutually_exclusive_with_snip(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--settings", "--snip"])

        assert excinfo.value.code != 0

    def test_mutually_exclusive_with_list_backends(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--settings", "--list-backends"])

        assert excinfo.value.code != 0


class TestEditorFlags:
    """`--editor`, and the two flags it replaced: the editor window opened
    on its own, from an app launcher, following the forward-or-become-resident
    shape `--settings` does.
    """

    @pytest.mark.parametrize(
        "flag,editor",
        [("--editor", "image"), ("--image-editor", "image"), ("--video-editor", "video")],
    )
    def test_forwards_to_an_already_running_instance(self, flag, editor):
        state = make_transport_state()
        state["claimed"] = True

        assert main([flag], transport=FakeTransport(state)) == 0
        assert state["forwarded_editor_requests"] == [editor]
        assert state["forwarded_open_paths"] == []

    def test_with_a_file_it_opens_the_file_by_its_type(self, tmp_path):
        state = make_transport_state()
        state["claimed"] = True
        target = tmp_path / "clip.mp4"
        target.write_bytes(b"")

        assert main(["--image-editor", str(target)], transport=FakeTransport(state)) == 0
        assert state["forwarded_open_paths"] == [target]
        assert state["forwarded_editor_requests"] == []

    def test_with_a_missing_file_it_says_so(self, tmp_path, capsys):
        state = make_transport_state()
        state["claimed"] = True

        assert main(["--video-editor", str(tmp_path / "gone.mp4")], transport=FakeTransport(state)) == 1
        assert state["forwarded_open_paths"] == []
        assert "gone.mp4 does not exist" in capsys.readouterr().err

    @pytest.mark.parametrize("flag", ["--editor", "--image-editor", "--video-editor"])
    def test_starts_a_resident_instance_showing_the_empty_editor(self, monkeypatch, flag):
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        state = make_transport_state()

        try:
            assert main([flag], registry=registry, transport=FakeTransport(state)) == 0
            assert created[0].editors.window.isVisible()
            assert created[0].editors.window.pages == []
            assert state["primary_on_editor_request"] is not None
            assert created[0].overlay.window is None
        finally:
            if created:
                close_editor(created[0])
                created[0].tray.qt.hide()

    def test_the_two_editors_are_mutually_exclusive(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--image-editor", "--video-editor"])

        assert excinfo.value.code != 0

    def test_mutually_exclusive_with_snip(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--video-editor", "--snip"])

        assert excinfo.value.code != 0


class TestAResidentFromBeforeTheEditors:
    """An upgrade can leave the old resident running, and it ignores the
    editors' requests. Without an ack, the editor opens in this process
    instead, and the user is told to restart Snipux."""

    @pytest.fixture
    def opened_here(self, monkeypatch):
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        monkeypatch.setattr(QApplication, "setQuitOnLastWindowClosed", lambda self, on: None)
        shown = []
        monkeypatch.setattr(EditorWindow, "show", lambda self: shown.append(self))
        yield shown
        for window in shown:
            window.close()

    @pytest.mark.parametrize("flag", ["--editor", "--image-editor", "--video-editor"])
    def test_an_unacknowledged_editor_opens_here(self, opened_here, capsys, flag):
        state = make_transport_state()
        state["claimed"] = True
        state["acknowledges"] = Delivery.IGNORED

        assert main([flag], transport=FakeTransport(state)) == 0
        assert [window.pages for window in opened_here] == [[]]
        assert "Quit Snipux from the tray and start it again" in capsys.readouterr().err

    def test_an_unacknowledged_recording_opens_here_in_the_player(
        self, opened_here, tmp_path
    ):
        state = make_transport_state()
        state["claimed"] = True
        state["acknowledges"] = Delivery.IGNORED
        target = tmp_path / "clip.webm"
        target.write_bytes(b"")

        assert main([str(target)], transport=FakeTransport(state)) == 0
        [window] = opened_here
        [page] = window.pages
        assert isinstance(page, PlayerWindow)
        assert page.path == target

    def test_a_busy_resident_gets_no_second_editor(self, opened_here, capsys):
        # It has the request, and acts on it once its event loop is free.
        state = make_transport_state()
        state["claimed"] = True
        state["acknowledges"] = Delivery.NO_ANSWER

        assert main(["--image-editor"], transport=FakeTransport(state)) == 0
        assert opened_here == []
        assert state["forwarded_editor_requests"] == ["image"]
        assert "busy" in capsys.readouterr().err

    def test_an_unreachable_resident_opens_here_without_blaming_its_version(
        self, opened_here, capsys
    ):
        state = make_transport_state()
        state["claimed"] = True
        state["acknowledges"] = Delivery.UNREACHABLE

        assert main(["--video-editor"], transport=FakeTransport(state)) == 0
        assert len(opened_here) == 1
        err = capsys.readouterr().err
        assert "could not reach" in err
        assert "older version" not in err

    def test_an_acknowledged_request_opens_nothing_here(self, opened_here):
        state = make_transport_state()
        state["claimed"] = True

        assert main(["--image-editor"], transport=FakeTransport(state)) == 0
        assert opened_here == []


class TestHistoryAndQuitFlags:
    """The tray menu's two jobs nothing else could do, for a desktop that
    shows no tray."""

    def test_quit_asks_the_running_one_to_stop(self):
        state = make_transport_state()
        state["claimed"] = True
        asked = []
        state["primary_on_quit_request"] = lambda: asked.append("quit")

        assert main(["--quit"], transport=FakeTransport(state)) == 0
        assert asked == ["quit"]

    def test_quit_with_none_running_starts_none(self, monkeypatch, capsys):
        monkeypatch.setattr(
            commands, "become_resident", lambda *a, **k: pytest.fail("started a resident to quit")
        )
        state = make_transport_state()

        assert main(["--quit"], transport=FakeTransport(state)) == 0
        assert state["claimed"] is False
        assert "not running" in capsys.readouterr().out

    @pytest.mark.parametrize("flag", ["--quit", "--history"])
    def test_an_older_resident_is_named_rather_than_silently_ignored(self, flag, capsys):
        state = make_transport_state()
        state["claimed"] = True
        state["acknowledges"] = Delivery.IGNORED

        assert main([flag], transport=FakeTransport(state)) == 1
        assert "older version" in capsys.readouterr().err

    def test_history_is_shown_by_the_running_one(self):
        state = make_transport_state()
        state["claimed"] = True
        asked = []
        state["primary_on_history_request"] = lambda: asked.append("history")

        assert main(["--history"], transport=FakeTransport(state)) == 0
        assert asked == ["history"]

    def test_history_starts_one_showing_it_when_none_runs(self, monkeypatch):
        started = []
        monkeypatch.setattr(
            commands, "become_resident", lambda *a, **kwargs: started.append(kwargs) or 0
        )

        assert main(
            ["--history"], registry=BackendRegistry(), transport=FakeTransport(make_transport_state())
        ) == 0
        assert started == [{"open_history_immediately": True}]

    def test_the_resident_listens_for_both(self, make_controller):
        state = make_transport_state()
        controller = make_controller(BackendRegistry(), FakeTransport(state))

        assert state["primary_on_history_request"] == controller.open_history
        assert state["primary_on_quit_request"] == controller.quit


class TestWhatTheResidentAcks:
    """Only a request the resident recognised is acked -- a malformed one
    gets the hang-up an older resident would give."""

    @pytest.mark.parametrize(
        "received,acted",
        [(b"I", True), (b"V", True), (b"P/x/shot.png", True), (b"P", False), (b"Ix", False), (b"", False),
         (b"H", True), (b"Q", True), (b"Qx", False), (b"Hx", False)],
    )
    def test_only_a_recognised_request_is_handled(self, received, acted):
        transport = QLocalSocketTransport("snipux-unused")

        handle = transport._recognise(received, _Handlers(
            lambda: None, lambda: None, lambda path: None, lambda editor: None,
            lambda: None, lambda: None,
        ))

        assert (handle is not None) is acted


class TestTheAckAgainstARealResident:
    """The real transport against a stand-in resident in its own process,
    so the wait for the ack is real: a resident that hangs up is one from
    before the editors, and one that is merely slow must get exactly one
    request and no editor opened beside it."""

    @staticmethod
    def _standin(tmp_path, mode):
        name = f"snipux-standin-{mode}-{tmp_path.name}"
        script = Path(__file__).resolve().parent / "standin_resident.py"
        process = subprocess.Popen(
            [sys.executable, str(script), name, mode], stdout=subprocess.PIPE, text=True
        )
        assert process.stdout.readline().strip() == "ready"
        return name, process

    @staticmethod
    def _payloads(process) -> list[str]:
        process.terminate()
        output, _ = process.communicate(timeout=10)
        return [line for line in output.splitlines() if line.startswith("payload")]

    def test_a_slow_ack_opens_nothing_here_and_sends_once(self, tmp_path, monkeypatch):
        name, process = self._standin(tmp_path, "slow")
        opened = []
        monkeypatch.setattr(delivery, "_open_editor_here", lambda **kwargs: opened.append(kwargs) or 0)
        try:
            exit_code = main(["--image-editor"], transport=QLocalSocketTransport(name))
        finally:
            payloads = self._payloads(process)

        assert exit_code == 0
        assert opened == []
        assert payloads == ["payload b'I'"]

    def test_a_hang_up_opens_the_editor_here(self, tmp_path, monkeypatch):
        name, process = self._standin(tmp_path, "old")
        opened = []
        monkeypatch.setattr(delivery, "_open_editor_here", lambda **kwargs: opened.append(kwargs) or 0)
        try:
            started = time.monotonic()
            exit_code = main(["--video-editor"], transport=QLocalSocketTransport(name))
            waited = time.monotonic() - started
        finally:
            payloads = self._payloads(process)

        assert exit_code == 0
        assert opened == [{"path": None, "older": True}]
        assert payloads == ["payload b'V'"]
        # A hang-up is not a timeout: nobody waits out ACK_TIMEOUT_S for it.
        assert waited < handoff.ACK_TIMEOUT_S / 2


class TestOpenPathArgument:
    """`snipux PATH` follows the same forward-or-become-resident shape
    `TestSnipFlag`/`TestSettingsFlag` above already cover -- opening an
    image you already have must not start a second, disconnected copy any
    more than a keybound snip or a Settings launch would.
    """

    def test_forwards_to_an_already_running_instance(self, tmp_path):
        state = make_transport_state()
        state["claimed"] = True  # simulates a resident instance already running
        target = tmp_path / "shot.png"
        QImage(8, 8, QImage.Format.Format_RGB32).save(str(target), "PNG")

        exit_code = main([str(target)], transport=FakeTransport(state))

        assert exit_code == 0
        assert state["forwarded_open_paths"] == [target]
        # Neither of the other requests: opening a file is its own thing.
        assert state["forwarded_requests"] == 0
        assert state["forwarded_settings_requests"] == 0

    def test_a_relative_path_arrives_absolute(self, monkeypatch, tmp_path):
        # The resident (or the process that becomes it) does not share this
        # one's working directory, so a relative PATH means nothing to it
        # unless it is made absolute here, before it travels.
        monkeypatch.chdir(tmp_path)
        QImage(8, 8, QImage.Format.Format_RGB32).save("shot.png", "PNG")
        state = make_transport_state()
        state["claimed"] = True

        exit_code = main(["shot.png"], transport=FakeTransport(state))

        assert exit_code == 0
        assert state["forwarded_open_paths"] == [tmp_path / "shot.png"]

    def test_starts_a_resident_instance_and_opens_the_review_window_when_nothing_is_running(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        state = make_transport_state()  # fresh: nothing resident yet
        target = tmp_path / "shot.png"
        QImage(64, 48, QImage.Format.Format_RGB32).save(str(target), "PNG")

        try:
            exit_code = main(
                [str(target)], registry=registry, transport=FakeTransport(state)
            )

            assert exit_code == 0
            assert state["forwarded_open_paths"] == []
            assert len(created) == 1
            # Stayed resident, same as --snip/--settings's own equivalent
            # test -- the *next* PATH (or --snip, or --settings) is
            # forwarded to it rather than this whole dance repeating.
            assert state["primary_on_open_request"] is not None
            assert len(created[0].editors.reviews) == 1
            assert created[0].editors.reviews[0].title_label.text() == "shot.png"
            assert created[0].editors.reviews[0].title_detail.text() == "64 × 48"
            # No overlay: opening a file must not also start a capture.
            assert created[0].overlay.window is None
        finally:
            if created:
                close_editor(created[0])
                created[0].tray.qt.hide()

    def test_a_recording_is_forwarded_too(self, tmp_path):
        state = make_transport_state()
        state["claimed"] = True
        target = tmp_path / "clip.mp4"
        target.write_bytes(b"")

        assert main([str(target)], transport=FakeTransport(state)) == 0
        assert state["forwarded_open_paths"] == [target]

    def test_a_missing_file_is_an_error_here_not_a_forward(self, tmp_path, capsys):
        state = make_transport_state()
        state["claimed"] = True

        exit_code = main([str(tmp_path / "typo.png")], transport=FakeTransport(state))

        assert exit_code == 1
        assert state["forwarded_open_paths"] == []
        assert "typo.png does not exist" in capsys.readouterr().err

    def test_a_file_no_editor_opens_is_an_error_here(self, tmp_path, capsys):
        state = make_transport_state()
        state["claimed"] = True
        target = tmp_path / "notes.txt"
        target.write_text("not a picture")

        exit_code = main([str(target)], transport=FakeTransport(state))

        assert exit_code == 1
        assert state["forwarded_open_paths"] == []
        assert "notes.txt is not an image or a recording" in capsys.readouterr().err

    def test_mutually_exclusive_with_snip(self, tmp_path):
        with pytest.raises(SystemExit) as excinfo:
            main(["--snip", str(tmp_path / "shot.png")])

        assert excinfo.value.code != 0

    def test_mutually_exclusive_with_settings(self, tmp_path):
        with pytest.raises(SystemExit) as excinfo:
            main([str(tmp_path / "shot.png"), "--settings"])

        assert excinfo.value.code != 0

    def test_mutually_exclusive_with_list_backends(self, tmp_path):
        with pytest.raises(SystemExit) as excinfo:
            main(["--list-backends", str(tmp_path / "shot.png")])

        assert excinfo.value.code != 0


class TestSetupFlag:
    """SNX-73/SNX-92: `--setup` dispatches to
    `platform.current.install_desktop_integration()` rather than building a
    registry or touching a display -- the desktop entry, autostart entry,
    and shortcut it installs have nothing to do with capture backends.
    Mocked on `platform.current` itself (whichever `Platform` the host this
    suite runs on resolves to -- `LinuxPlatform`/`WindowsPlatform`, both
    real per CLAUDE.md's "development happens on Windows and in an Ubuntu
    VM"), not on `setup_desktop.run_setup()`, which only `LinuxPlatform`
    calls; `install_desktop_integration()`'s own real behaviour is covered
    directly in test_setup_desktop.py (Linux) and test_platform.py
    (Windows) -- this only proves main() reaches it.
    """

    def test_dispatches_to_install_desktop_integration_and_returns_its_exit_code(
        self, monkeypatch
    ):
        calls = []
        monkeypatch.setattr(
            platform.current,
            "install_desktop_integration",
            lambda **kwargs: calls.append("called") or 0,
        )

        exit_code = main(["--setup"])

        assert exit_code == 0
        assert calls == ["called"]

    def test_propagates_a_nonzero_exit_code_from_install_desktop_integration(self, monkeypatch):
        monkeypatch.setattr(
            platform.current, "install_desktop_integration", lambda **kwargs: 1
        )

        assert main(["--setup"]) == 1

    def test_does_not_build_a_registry(self, monkeypatch):
        # A registry built here would mean --setup pays for probing real
        # capture backends it has no use for; build_default_registry raising
        # proves it's never called on this path.
        monkeypatch.setattr(
            platform.current, "install_desktop_integration", lambda **kwargs: 0
        )

        def must_not_be_called():
            raise AssertionError("build_default_registry() must not run for --setup")

        monkeypatch.setattr(commands, "build_default_registry", must_not_be_called)

        main(["--setup"])

    def test_mutually_exclusive_with_snip(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--setup", "--snip"])

        assert excinfo.value.code != 0

    def test_mutually_exclusive_with_list_backends(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--setup", "--list-backends"])

        assert excinfo.value.code != 0


class TestRemoveFlag:
    """SNX-83/SNX-92: `--remove` dispatches to
    `platform.current.remove_desktop_integration()` the same way `--setup`
    dispatches to `install_desktop_integration()` -- undoing the desktop
    entry, autostart entry, installed icons, and shortcut has nothing to do
    with capture backends either. `remove_desktop_integration()`'s own
    behaviour is covered directly in test_setup_desktop.py (Linux) and
    test_platform.py (Windows); this only proves main() reaches it.
    """

    def test_dispatches_to_remove_desktop_integration_and_returns_its_exit_code(
        self, monkeypatch
    ):
        calls = []
        monkeypatch.setattr(
            platform.current,
            "remove_desktop_integration",
            lambda: calls.append("called") or 0,
        )

        exit_code = main(["--remove"])

        assert exit_code == 0
        assert calls == ["called"]

    def test_propagates_a_nonzero_exit_code_from_remove_desktop_integration(self, monkeypatch):
        monkeypatch.setattr(platform.current, "remove_desktop_integration", lambda: 1)

        assert main(["--remove"]) == 1

    def test_does_not_build_a_registry(self, monkeypatch):
        # A registry built here would mean --remove pays for probing real
        # capture backends it has no use for; build_default_registry raising
        # proves it's never called on this path.
        monkeypatch.setattr(platform.current, "remove_desktop_integration", lambda: 0)

        def must_not_be_called():
            raise AssertionError("build_default_registry() must not run for --remove")

        monkeypatch.setattr(commands, "build_default_registry", must_not_be_called)

        main(["--remove"])

    def test_mutually_exclusive_with_setup(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--remove", "--setup"])

        assert excinfo.value.code != 0

    def test_mutually_exclusive_with_snip(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--remove", "--snip"])

        assert excinfo.value.code != 0

    def test_mutually_exclusive_with_list_backends(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--remove", "--list-backends"])

        assert excinfo.value.code != 0


class TestQLocalSocketTransportRace:
    def test_try_claim_reports_not_primary_when_listen_loses_the_race(self, monkeypatch):
        # AC: "two presses in quick succession with nothing running produce
        # one running instance, not two." On the Linux target, two
        # near-simultaneous try_claim() calls can both pass the connect
        # probe (neither server is listening yet) and then race into
        # listen() -- Unix domain sockets make exactly one of those two
        # calls fail, per Qt's own documented contract for listen(). This
        # dev machine's QLocalServer doesn't reproduce that exclusivity
        # itself (a real cross-platform difference, not a test flake), so
        # the loser's listen() failure is simulated directly rather than
        # relied upon -- this exercises the same branch a real race on
        # Linux would take: try_claim() must report False, not True, and
        # must not leave `_server` pointing at a server that never actually
        # started listening.
        # The winner answers the loser's second probe, made once its own
        # listen() has failed.
        answers = iter([False, True])
        monkeypatch.setattr(QLocalSocket, "waitForConnected", lambda self, timeout: next(answers))
        monkeypatch.setattr(QLocalServer, "listen", lambda self, name: False)
        transport = QLocalSocketTransport(f"snipux-test-race-{id(self)}")

        assert transport.try_claim() is False
        assert transport._server is None

    def test_try_claim_says_why_when_nobody_answers_and_it_cannot_listen(self, monkeypatch):
        # Neither a resident nor a race: the socket's folder is missing,
        # read-only or too deep. Reporting False sent the request to
        # nobody and exited 0 -- a shortcut that silently did nothing.
        monkeypatch.setattr(QLocalSocket, "waitForConnected", lambda self, timeout: False)
        monkeypatch.setattr(QLocalServer, "listen", lambda self, name: False)
        name = f"snipux-test-deaf-{id(self)}"
        transport = QLocalSocketTransport(name)

        with pytest.raises(ClaimError) as raised:
            transport.try_claim()

        assert handoff.listening_place(name) in str(raised.value)
        assert transport._server is None


class TestTheCannotListenMessage:
    def test_a_socket_path_names_its_folder_to_check(self, monkeypatch):
        folder = os.path.join("some", "deep", "tmp")
        monkeypatch.setattr(
            handoff, "listening_place", lambda name: os.path.join(folder, name)
        )

        message = _cannot_listen_message("snipux-resident")

        assert os.path.join(folder, "snipux-resident") in message
        assert f"Check that {folder} exists" in message

    def test_a_named_pipe_has_no_folder_to_check(self, monkeypatch):
        monkeypatch.setattr(handoff, "listening_place", lambda name: name)

        message = _cannot_listen_message("snipux-resident")

        assert "snipux-resident" in message
        assert "Check that" not in message


@skip_on_windows("a named pipe, not a socket with a path and an owner")
class TestOneResidentPerUser:
    """The socket was one name in /tmp for the whole machine, so a second
    person logged in had no snipux: the first one's answered for both."""

    def _name(self, monkeypatch, tmp_path, *, tmpdir=None, runtime=None):
        for variable, value in (("TMPDIR", tmpdir), ("XDG_RUNTIME_DIR", runtime)):
            if value is None:
                monkeypatch.delenv(variable, raising=False)
            else:
                monkeypatch.setenv(variable, str(value))
        return handoff._server_name()

    def test_it_is_in_the_sessions_own_runtime_folder(self, monkeypatch, tmp_path):
        with tempfile.TemporaryDirectory(prefix="sx", dir="/tmp") as runtime:
            name = self._name(monkeypatch, tmp_path, runtime=runtime)

            assert name == f"{runtime}/snipux-resident"

    def test_without_one_the_user_is_in_the_name(self, monkeypatch, tmp_path):
        names = []
        for user in (1000, 1001):
            monkeypatch.setattr(handoff.os, "getuid", lambda user=user: user)
            names.append(self._name(monkeypatch, tmp_path))

        assert names == ["/tmp/snipux-resident-1000", "/tmp/snipux-resident-1001"]

    def test_a_runtime_folder_that_is_not_ours_is_not_used(self, monkeypatch, tmp_path):
        monkeypatch.setattr(handoff, "is_foreign", lambda path: True)

        assert self._name(monkeypatch, tmp_path, runtime=tmp_path).startswith("/tmp/snipux")

    def test_a_path_too_long_for_a_socket_is_not_used(self, monkeypatch, tmp_path):
        deep = tmp_path / ("x" * 100)
        deep.mkdir()

        assert self._name(monkeypatch, tmp_path, runtime=deep).startswith("/tmp/snipux")

    def test_a_launch_given_its_own_tmpdir_keeps_to_it(self, monkeypatch, tmp_path):
        name = self._name(monkeypatch, tmp_path, tmpdir=tmp_path, runtime="/run/user/7")

        assert Path(name).parent == tmp_path

    @pytest.fixture
    def addressed(self, monkeypatch, tmp_path):
        """The default name and the old one, both in this test's folder --
        short, as a socket's path must be."""
        with tempfile.TemporaryDirectory(prefix="sx", dir="/tmp") as folder:
            monkeypatch.setenv("TMPDIR", folder)
            name = f"{folder}/new"
            monkeypatch.setattr(handoff, "SERVER_NAME", name)
            monkeypatch.setattr(handoff, "LEGACY_SERVER_NAME", f"{folder}/old")
            yield name, f"{folder}/old"

    def _listen(self, name):
        # Held for the whole test, for the reason `TestHandoff._resident` is.
        self._older = QLocalSocketTransport(name)
        assert self._older.try_claim()
        heard = []
        self._older.listen(
            lambda: heard.append("snip"), lambda: None, lambda path: None, lambda editor: None
        )
        return heard

    @staticmethod
    def _wait_for(heard):
        deadline = time.monotonic() + 2
        while not heard and time.monotonic() < deadline:
            QTest.qWait(10)

    def test_a_resident_left_by_an_upgrade_is_found_and_not_joined(self, addressed):
        new, old = addressed
        heard = self._listen(old)

        launch = QLocalSocketTransport(new)

        assert launch.try_claim() is False
        launch.send_snip_request()
        self._wait_for(heard)
        assert heard == ["snip"]
        assert os.path.exists(old), "the old resident's socket must be left alone"

    def test_forwarding_finds_it_too(self, addressed):
        new, old = addressed
        heard = self._listen(old)

        assert handoff.forward(["--snip"], server_name=new) is True
        self._wait_for(heard)
        assert heard == ["snip"]

    def test_somebody_elses_socket_is_never_connected_to(self, addressed, monkeypatch):
        new, old = addressed
        self._listen(old)
        monkeypatch.setattr(handoff.os, "getuid", lambda: os.geteuid() + 1)

        assert old not in handoff.addresses(new)
        assert handoff.forward(["--snip"], server_name=new) is False


class TestListeningPlace:
    def test_is_the_socket_path_where_there_are_unix_sockets(self, monkeypatch):
        monkeypatch.setattr(
            handoff.socket, "AF_UNIX", getattr(handoff.socket, "AF_UNIX", 1), raising=False
        )

        assert handoff.listening_place("snipux-x") == handoff.socket_path("snipux-x")

    def test_is_the_bare_name_for_a_named_pipe(self, monkeypatch):
        monkeypatch.delattr(handoff.socket, "AF_UNIX", raising=False)

        assert handoff.listening_place("snipux-x") == "snipux-x"


def _stub_dispatch(monkeypatch, argv, *, relaunched=False):
    """Stub everything `cli()`/`gui()` can dispatch to, recording the order
    it was reached in. `reattach_console` is recorded with the keyword it
    was given, since whether a launch joins its parent's console is half of
    what #52 decides.
    """
    monkeypatch.setattr(sys, "argv", argv)
    calls = []
    monkeypatch.setattr(
        entry, "reattach_console", lambda **kwargs: calls.append(("reattach", kwargs))
    )
    monkeypatch.setattr(entry, "main", lambda: calls.append("main") or 0)
    monkeypatch.setattr(
        entry, "run_resident_app", lambda: calls.append("run_resident_app") or 0
    )
    monkeypatch.setattr(
        platform.current,
        "relaunch_without_console",
        lambda: calls.append("relaunch") or relaunched,
    )
    return calls


class TestCli:
    """`reattach_console` (SNX-100) is stubbed out in every test here, the
    same reasoning `TestWindowsHotkeyIntegration` already applies to
    `RegisterHotKey`: it is a real Win32 call on whatever machine runs this
    suite, and cli() must reach it on every dispatch path without this
    file's own assertions depending on (or corrupting) this process's
    actual stdout/stderr. `relaunch_without_console` is stubbed for the
    same reason -- on Windows it would really start a process.
    """

    def test_dispatches_to_main_when_given_arguments(self, monkeypatch):
        calls = _stub_dispatch(monkeypatch, ["snipux", "--list-backends"])

        cli()

        assert calls == [("reattach", {"attach": True}), "main"]

    def test_dispatches_to_run_resident_app_when_given_none(self, monkeypatch):
        calls = _stub_dispatch(monkeypatch, ["snipux"])

        cli()

        assert calls == [("reattach", {"attach": False}), "relaunch", "run_resident_app"]

    def test_a_launch_handed_to_the_stable_install_ends_with_its_exit_code(self, monkeypatch):
        # The portable Windows exe finishes every launch from the folder
        # build it installed. Doing the work here as well would be two.
        calls = _stub_dispatch(monkeypatch, ["snipux", "--list-backends"])
        handed = []
        monkeypatch.setattr(
            platform.current,
            "hand_off_to_stable_install",
            lambda arguments: handed.append(arguments) or 3,
        )

        assert cli() == 3
        assert handed == [["--list-backends"]]
        assert calls == []

    def test_a_launch_that_is_not_handed_off_carries_on(self, monkeypatch):
        calls = _stub_dispatch(monkeypatch, ["snipux", "--list-backends"])
        monkeypatch.setattr(
            platform.current, "hand_off_to_stable_install", lambda arguments: None
        )

        assert cli() == 0
        assert calls == [("reattach", {"attach": True}), "main"]

    def test_reattaches_the_console_before_dispatching(self, monkeypatch):
        # Order matters (SNX-100's own acceptance criterion): main()/
        # run_resident_app() may print before returning, so the console
        # must already be sorted out by the time either one is reached.
        calls = _stub_dispatch(monkeypatch, ["snipux"])

        cli()

        assert calls[0][0] == "reattach"

    def test_a_relaunched_bare_launch_returns_without_becoming_resident(self, monkeypatch):
        # #52: on Windows a bare `snipux` hands the tray app to `snipuxw`
        # and exits, so the console it was typed into can close without
        # closing Snipux. Becoming resident as well would be two copies.
        calls = _stub_dispatch(monkeypatch, ["snipux"], relaunched=True)

        assert cli() == 0
        assert "run_resident_app" not in calls

    def test_a_launch_that_cannot_claim_says_so_and_fails(self, monkeypatch, capsys):
        _stub_dispatch(monkeypatch, ["snipux"])

        def cannot_claim():
            raise ClaimError("Snipux can't start: it could not listen at /x/snipux.")

        monkeypatch.setattr(entry, "run_resident_app", cannot_claim)
        shown = []
        monkeypatch.setattr(
            QMessageBox, "warning", lambda parent, title, text: shown.append(text)
        )

        assert cli() == 1
        assert "could not listen at /x/snipux" in capsys.readouterr().err
        assert shown == ["Snipux can't start: it could not listen at /x/snipux."]

    def test_a_command_is_never_relaunched(self, monkeypatch):
        # `--update`/`--setup`/`--help` print where they were typed. A
        # detached process has nowhere to print to.
        calls = _stub_dispatch(monkeypatch, ["snipux", "--update"], relaunched=True)

        cli()

        assert "relaunch" not in calls
        assert calls[-1] == "main"

    def test_only_a_command_joins_the_parent_console(self, monkeypatch):
        # #52: a resident app attached to a terminal's console is ended
        # when that terminal closes -- the bug, reached from the inside.
        with_arguments = _stub_dispatch(monkeypatch, ["snipux", "--snip"])
        cli()
        without_arguments = _stub_dispatch(monkeypatch, ["snipux"])
        cli()

        assert with_arguments[0] == ("reattach", {"attach": True})
        assert without_arguments[0] == ("reattach", {"attach": False})


class TestGui:
    """`gui()` is `snipuxw`, the windowless launcher (#52): what the Windows
    shortcuts run and what a bare `snipux` hands off to.
    """

    def test_dispatches_like_cli_when_given_arguments(self, monkeypatch):
        calls = _stub_dispatch(monkeypatch, ["snipuxw", "--list-backends"])

        gui()

        assert calls == [("reattach", {"attach": True}), "main"]

    def test_becomes_resident_itself_and_never_relaunches(self, monkeypatch):
        # It is the thing a relaunch starts; relaunching from here would
        # only start another copy of itself, forever.
        calls = _stub_dispatch(monkeypatch, ["snipuxw"], relaunched=True)

        gui()

        assert calls == [("reattach", {"attach": False}), "run_resident_app"]


class TestEntryPoints:
    """pyproject.toml's entry points are the only thing that makes `snipux`
    and `snipuxw` exist, and a typo there ships an exe that dies on import
    -- nothing else in the suite would ever run it.
    """

    def _entry_points(self):
        tomllib = pytest.importorskip("tomllib", reason="tomllib is Python 3.11+")
        pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
        project = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]
        return project["scripts"], project["gui-scripts"]

    def test_the_console_and_windowless_launchers_are_both_declared(self):
        scripts, gui_scripts = self._entry_points()

        assert scripts == {"snipux": "snipux.handoff:cli"}
        assert gui_scripts == {"snipuxw": "snipux.handoff:gui"}

    def test_every_entry_point_resolves_to_a_callable(self):
        import importlib

        scripts, gui_scripts = self._entry_points()

        for target in [*scripts.values(), *gui_scripts.values()]:
            module_name, _, attribute = target.partition(":")
            assert callable(getattr(importlib.import_module(module_name), attribute)), target


_NO_SOCKET_FILE = (
    "QLocalServer is a named pipe on Windows, not a socket file the handoff can "
    "reach -- a request there always takes the full path, which is tested elsewhere"
)


class TestHandoff:
    """A request from `snipux --snip` or `--settings`, with a snipux already
    running, is forwarded over the resident's own socket without Qt. The
    shortcut's process used to import the whole app and build a
    QApplication before sending one byte: a third of the time a snip took
    to appear.
    """

    def _resident(self, tmp_path):
        name = f"snipux-handoff-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        # Held for the whole test. Nothing else references it except a cycle
        # through its own signal connections, so it lived only until the next
        # garbage collection -- which then deleted its socket file, and
        # `handoff.forward` found nothing to connect to. Whether that fell
        # between this and the forward was luck, and a change elsewhere that
        # merely allocated a few more objects moved it onto CI.
        self._server = server
        heard = []
        server.listen(
            lambda: heard.append("snip"),
            lambda: heard.append("settings"),
            lambda path: heard.append(("open", path)),
            lambda editor: heard.append(("editor", editor)),
            lambda: heard.append("history"),
            lambda: heard.append("quit"),
        )
        return name, heard

    @staticmethod
    def _settle():
        QApplication.processEvents()
        QTest.qWait(50)
        QApplication.processEvents()

    @skip_on_windows(_NO_SOCKET_FILE)
    @pytest.mark.parametrize(
        "argument,expected",
        [
            ("--snip", "snip"),
            ("--settings", "settings"),
        ],
    )
    def test_a_request_reaches_a_running_resident(self, tmp_path, argument, expected):
        name, heard = self._resident(tmp_path)

        assert handoff.forward([argument], server_name=name) is True
        self._settle()

        assert heard == [expected]

    @skip_on_windows(_NO_SOCKET_FILE)
    def test_a_path_reaches_a_running_resident(self, tmp_path):
        name, heard = self._resident(tmp_path)
        target = tmp_path / "shot.png"
        target.write_bytes(b"")

        assert self._forward_from_another_process(name, [str(target)]) == "True"
        assert heard == [("open", target)]

    @skip_on_windows(_NO_SOCKET_FILE)
    def test_a_relative_path_arrives_absolute(self, tmp_path, monkeypatch):
        name, heard = self._resident(tmp_path)
        (tmp_path / "shot.png").write_bytes(b"")

        assert self._forward_from_another_process(name, ["shot.png"], cwd=tmp_path) == "True"
        assert heard == [("open", tmp_path / "shot.png")]

    @skip_on_windows(
        "Same nested-wait timing gap TestSnipRequestProtocol."
        "test_a_real_request_is_delivered documents: with server and client "
        "in one process, Windows' named-pipe backend misses the flushed "
        "bytes. The wire format this proves is the same bytes on every OS."
    )
    def test_a_windows_style_path_survives_the_wire_intact(self, tmp_path):
        # handoff.forward()'s own os.path.abspath() is POSIX-flavoured on
        # this runner (it would prepend a Linux cwd to a "C:\..." string,
        # which is not what proves anything about the wire format) -- what
        # this is really about is QLocalSocketTransport's own half of the
        # protocol: a path carried as os.fsencode/os.fsdecode bytes, not
        # text, arrives unchanged whatever OS's shape it has.
        name = f"snipux-handoff-windows-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        heard = []
        server.listen(lambda: None, lambda: None, lambda path: heard.append(path), lambda editor: None)
        client = QLocalSocketTransport(name)
        windows_path = Path(r"C:\Users\Cody\My Pictures\shot from a friend.png")

        client.send_open_request(windows_path)
        self._settle()

        assert heard == [windows_path]

    @skip_on_windows(_NO_SOCKET_FILE)
    def test_forwarding_loads_neither_qt_nor_the_app(self, tmp_path):
        name, heard = self._resident(tmp_path)
        code = (
            "import sys; from snipux import handoff; "
            f"delivered = handoff.forward(['--snip'], server_name={name!r}); "
            "loaded = sorted(m for m in sys.modules "
            "if m.startswith(('PyQt6', 'snipux.app', 'snipux.overlay'))); "
            "print(delivered, loaded)"
        )
        root = Path(__file__).resolve().parent.parent

        result = subprocess.run(
            [sys.executable, "-c", code], cwd=root, capture_output=True, text=True, timeout=30
        )
        self._settle()

        assert result.stdout.strip() == "True []", result.stderr
        assert heard == ["snip"]

    def _forward_from_another_process(self, name, arguments, cwd=None) -> str:
        """`handoff.forward` from a second process, with this one's event
        loop running meanwhile: a request that waits for the resident's ack
        cannot get it from a resident blocked in the same thread."""
        root = Path(__file__).resolve().parent.parent
        code = (
            f"import sys; sys.path.insert(0, {str(root)!r}); from snipux import handoff; "
            f"print(handoff.forward({arguments!r}, server_name={name!r}))"
        )
        client = subprocess.Popen(
            [sys.executable, "-c", code], cwd=cwd or root, stdout=subprocess.PIPE, text=True
        )
        deadline = time.monotonic() + 20
        while client.poll() is None and time.monotonic() < deadline:
            QApplication.processEvents()
            QTest.qWait(10)
        self._settle()
        return client.stdout.read().strip()

    @skip_on_windows(_NO_SOCKET_FILE)
    @pytest.mark.parametrize("flag,editor", [("--editor", "image"), ("--video-editor", "video")])
    def test_a_resident_acknowledges_an_editor_request(self, tmp_path, flag, editor):
        name, heard = self._resident(tmp_path)

        assert self._forward_from_another_process(name, [flag]) == "True"
        assert heard == [("editor", editor)]

    @skip_on_windows(_NO_SOCKET_FILE)
    @pytest.mark.parametrize("request_", ["history", "quit"])
    def test_a_resident_acknowledges_history_and_quit(self, tmp_path, request_):
        name, heard = self._resident(tmp_path)

        assert self._forward_from_another_process(name, [f"--{request_}"]) == "True"
        assert heard == [request_]

    def test_nothing_listening_is_not_delivered(self, tmp_path):
        assert handoff.forward(["--snip"], server_name=f"snipux-nobody-{tmp_path.name}") is False

    @skip_on_windows(_NO_SOCKET_FILE)
    def test_a_socket_file_left_by_a_resident_that_died_is_not_delivered(self, tmp_path):
        name = f"snipux-stale-{tmp_path.name}"
        path = handoff.socket_path(name)
        stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        stale.bind(path)
        stale.close()
        try:
            assert handoff.forward(["--snip"], server_name=name) is False
        finally:
            os.unlink(path)

    @pytest.mark.parametrize(
        "arguments", [[], ["--snip", "--settings"], ["--list-backends"], ["--update"]]
    )
    def test_only_a_lone_request_is_forwarded(self, monkeypatch, arguments):
        def refuse(*args, **kwargs):
            raise AssertionError("only a lone request may reach the socket")

        monkeypatch.setattr(
            handoff, "socket", SimpleNamespace(AF_UNIX=1, SOCK_STREAM=1, socket=refuse)
        )

        assert handoff.forward(arguments) is False

    @pytest.mark.parametrize("name", ["typo.png", "notes.txt"])
    def test_a_path_the_cli_must_explain_is_not_forwarded(self, monkeypatch, tmp_path, name):
        # A missing file, or one no editor opens, goes to the full CLI so
        # the error lands in the terminal it was typed into.
        def refuse(*args, **kwargs):
            raise AssertionError("this path belongs to the full CLI")

        monkeypatch.setattr(
            handoff, "socket", SimpleNamespace(AF_UNIX=1, SOCK_STREAM=1, socket=refuse)
        )
        (tmp_path / "notes.txt").write_text("not a picture")

        assert handoff.forward([str(tmp_path / name)]) is False

    @staticmethod
    def _capture_payloads(monkeypatch, reply: bytes | None = handoff.ACK) -> list:
        """`reply` is what the resident sends back: the ack, b"" for a
        hang-up, or None for silence until the timeout."""
        sent = []

        class Connection:
            def __init__(self, *args):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def settimeout(self, seconds):
                pass

            def connect(self, path):
                pass

            def sendall(self, payload):
                sent.append(payload)

            def recv(self, size):
                if reply is None:
                    raise TimeoutError("no ack")
                return reply[:size]

        monkeypatch.setattr(
            handoff, "socket", SimpleNamespace(AF_UNIX=1, SOCK_STREAM=1, socket=Connection)
        )
        return sent

    @pytest.mark.parametrize(
        "flag,byte", [("--editor", b"I"), ("--image-editor", b"I"), ("--video-editor", b"V")]
    )
    def test_an_editor_flag_alone_asks_for_that_editor(self, monkeypatch, flag, byte):
        sent = self._capture_payloads(monkeypatch)

        assert handoff.forward([flag]) is True
        assert sent == [byte]

    def test_an_editor_flag_with_a_file_opens_the_file(self, monkeypatch, tmp_path):
        # What a desktop entry's `Exec=snipux --editor %f` runs when
        # it is handed a file.
        sent = self._capture_payloads(monkeypatch)
        target = tmp_path / "clip.mp4"
        target.write_bytes(b"")

        assert handoff.forward(["--editor", str(target)]) is True
        assert sent == [handoff.ROUTED_OPEN_PREFIX + os.fsencode(str(target))]

    @pytest.mark.parametrize("arguments", [["--image-editor"], ["shot.png"]])
    def test_a_resident_that_does_not_acknowledge_takes_the_full_path(
        self, monkeypatch, tmp_path, arguments
    ):
        # A resident from before the editors drops these without a word.
        monkeypatch.chdir(tmp_path)
        (tmp_path / "shot.png").write_bytes(b"")
        self._capture_payloads(monkeypatch, reply=b"")

        assert handoff.forward(arguments) is False

    def test_a_busy_resident_is_not_sent_the_request_twice(self, monkeypatch, capsys):
        # True, so the full CLI does not resend it: the resident has it.
        sent = self._capture_payloads(monkeypatch, reply=None)

        assert handoff.forward(["--image-editor"]) is True
        assert sent == [b"I"]
        assert "busy" in capsys.readouterr().err

    def test_a_snip_still_needs_no_ack(self, monkeypatch):
        sent = self._capture_payloads(monkeypatch, reply=b"")

        assert handoff.forward(["--snip"]) is True
        assert sent == [handoff.SNIP_REQUEST]

    def test_a_flag_after_an_editor_flag_is_not_a_file(self, monkeypatch):
        # `--image-editor --snip` is an argparse error, not a snip.
        sent = self._capture_payloads(monkeypatch)

        assert handoff.forward(["--image-editor", "--snip"]) is False
        assert sent == []

    def test_its_suffix_copy_matches_the_editors(self):
        assert set(handoff._OPENABLE_SUFFIXES) == set(
            tokens.EDITOR_IMAGE_SUFFIXES + tokens.EDITOR_RECORDING_SUFFIXES
        )

    @pytest.mark.parametrize("entry", ["cli", "gui"])
    def test_an_undelivered_request_takes_the_full_path(self, monkeypatch, entry):
        monkeypatch.setattr(handoff, "forward", lambda arguments: False)
        monkeypatch.setattr(app, entry, lambda: 7)
        monkeypatch.setattr(handoff.sys, "argv", ["snipux", "--snip"])

        assert getattr(handoff, entry)() == 7

    @pytest.mark.parametrize("entry", ["cli", "gui"])
    def test_a_delivered_request_returns_without_the_full_path(self, monkeypatch, entry):
        def must_not_run():
            raise AssertionError("the full CLI must not run for a delivered request")

        monkeypatch.setattr(handoff, "forward", lambda arguments: True)
        monkeypatch.setattr(app, entry, must_not_run)
        monkeypatch.setattr(handoff.sys, "argv", ["snipux", "--snip"])

        assert getattr(handoff, entry)() == 0


class TestCrashLog:
    """PyQt6 aborts the process when an exception escapes a Python override
    of a Qt virtual, unless `sys.excepthook` has been replaced -- which is
    how one missing provider method made Window mode kill snipux outright.
    These pin that the crash log keeps the process alive, leaves something
    a user can find, and cannot flood the disk doing it.
    """

    @staticmethod
    def _raise_and_report(message):
        try:
            raise ValueError(message)
        except ValueError as error:
            sys.excepthook(type(error), error, error.__traceback__)

    def test_an_exception_in_a_qt_handler_is_logged_and_the_process_lives(
        self, tmp_path
    ):
        log = tmp_path / "crash.log"
        install_crash_log(lambda: log)

        class Exploding(QObject):
            def event(self, event):
                raise RuntimeError("raised inside a Qt handler")

        # Getting past this line is half the test: under the default hook
        # PyQt6 calls qFatal() here and the whole run aborts.
        QCoreApplication.sendEvent(Exploding(), QEvent(QEvent.Type.User))

        text = log.read_text()
        assert "RuntimeError: raised inside a Qt handler" in text
        assert f"snipux {__version__}" in text

    def test_the_same_traceback_is_written_once(self, tmp_path):
        # The crash this exists for raised on every mouse move.
        log = tmp_path / "crash.log"
        install_crash_log(lambda: log)
        try:
            raise ValueError("every mouse move")
        except ValueError as error:
            for _ in range(50):
                sys.excepthook(type(error), error, error.__traceback__)

        assert log.read_text().count("ValueError: every mouse move") == 1

    def test_a_log_past_the_limit_keeps_only_whole_recent_entries(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(crashlog, "_CRASH_LOG_LIMIT_BYTES", 4000)
        log = tmp_path / "crash.log"
        install_crash_log(lambda: log)

        for n in range(100):
            self._raise_and_report(f"distinct failure {n}")

        text = log.read_text()
        assert "distinct failure 99" in text
        assert "distinct failure 0\n" not in text
        assert text.startswith("--- ")
        assert len(text.encode()) < 8000

    def test_a_log_that_cannot_be_written_does_not_raise(self, tmp_path):
        not_a_directory = tmp_path / "in-the-way"
        not_a_directory.write_text("")
        install_crash_log(lambda: not_a_directory / "crash.log")

        self._raise_and_report("nowhere to write this")

    def test_the_user_is_told_once_per_distinct_failure(self, tmp_path):
        # Logged and nothing else, a snip that failed to open looked like a
        # hotkey that had stopped working.
        told = []
        install_crash_log(lambda: tmp_path / "crash.log", notify=told.append)

        for _ in range(3):
            self._raise_and_report("the overlay would not open")

        assert len(told) == 1
        assert "the overlay would not open" in told[0]
        assert "crash.log" in told[0]

    def test_an_error_whose_message_changes_is_announced_once(self, tmp_path):
        # A paint error carrying a position would otherwise be a balloon on
        # every frame.
        told = []
        install_crash_log(lambda: tmp_path / "crash.log", notify=told.append)

        for n in range(5):
            self._raise_and_report(f"bad point ({n}, {n})")

        assert len(told) == 1

    def test_a_second_failure_of_the_same_type_elsewhere_is_announced(self, tmp_path):
        # Days into a session the second AttributeError is rarely the first
        # one again; keyed on the type alone it was logged and never shown.
        told = []
        install_crash_log(lambda: tmp_path / "crash.log", notify=told.append)

        self._raise_and_report("the overlay would not open")
        try:
            raise ValueError("the recording would not start")
        except ValueError as error:
            sys.excepthook(type(error), error, error.__traceback__)

        assert len(told) == 2
        assert "the recording would not start" in told[1]

    def test_a_tray_already_gone_does_not_raise_from_the_hook(self, tmp_path):
        def gone(_message):
            raise RuntimeError("wrapped C/C++ object has been deleted")

        install_crash_log(lambda: tmp_path / "crash.log", notify=gone)

        self._raise_and_report("while quitting")

    def test_becoming_resident_installs_it(self, monkeypatch):
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        installed = []
        monkeypatch.setattr(
            resident, "install_crash_log", lambda **_kwargs: installed.append(True)
        )
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)

        try:
            run_resident_app(
                registry=BackendRegistry(),
                transport=FakeTransport(make_transport_state()),
            )

            assert installed == [True]
        finally:
            created[0].tray.qt.hide()


class FakeCaptureBackend(CaptureBackend):
    """Unlike the module's `FakeBackend` (which always raises), this
    returns a real, small `Frame` — for exercising the actual
    capture -> overlay flow.
    """

    def __init__(self, frame: Frame):
        self._frame = frame

    def name(self):
        return "fake"

    def is_available(self):
        return True

    def capture(self):
        return self._frame


class FakeGeometryProvider(GeometryProvider):
    """Stands in for `X11WindowGeometryProvider` in controller tests, so
    they can assert on *identity* (this exact instance reached the
    overlay) without depending on a real X11 session or `wmctrl`.
    """

    def is_available(self):
        return True

    def window_at(self, point):
        return None


class FailingCaptureBackend(CaptureBackend):
    def name(self):
        return "failing"

    def is_available(self):
        return True

    def capture(self):
        raise RuntimeError("capture failed")


def make_capture_frame(size=(400, 200)) -> Frame:
    image = QImage(*size, QImage.Format.Format_RGB32)
    image.fill(FILL_COLOR)
    return Frame(image=image, logical_origin=QPointF(0, 0), logical_size=QSizeF(*size))


class TestTransportSingleInstance:
    def test_first_launch_claims_and_forwards_nothing(self):
        state = make_transport_state()
        transport = FakeTransport(state)

        assert transport.try_claim() is True
        assert state["forwarded_requests"] == 0

    def test_second_launch_fails_to_claim_and_forwards_a_request(self):
        state = make_transport_state()
        first = FakeTransport(state)
        second = FakeTransport(state)
        first.try_claim()

        assert second.try_claim() is False

        second.send_snip_request()
        assert state["forwarded_requests"] == 1

    def test_forwarded_request_reaches_the_primarys_listener(self):
        state = make_transport_state()
        first = FakeTransport(state)
        second = FakeTransport(state)
        first.try_claim()
        received = []
        first.listen(lambda: received.append(True), lambda: None, lambda path: None, lambda editor: None)

        second.try_claim()
        second.send_snip_request()

        assert received == [True]

    def test_forwarded_settings_request_reaches_the_primarys_listener(self):
        state = make_transport_state()
        first = FakeTransport(state)
        second = FakeTransport(state)
        first.try_claim()
        received = []
        first.listen(lambda: None, lambda: received.append(True), lambda path: None, lambda editor: None)

        second.try_claim()
        second.send_settings_request()

        assert received == [True]

    def test_forwarded_open_request_reaches_the_primarys_listener(self):
        state = make_transport_state()
        first = FakeTransport(state)
        second = FakeTransport(state)
        first.try_claim()
        received = []
        first.listen(lambda: None, lambda: None, lambda path: received.append(path), lambda editor: None)

        second.try_claim()
        second.send_open_request(Path("/tmp/shot.png"))

        assert received == [Path("/tmp/shot.png")]


def close_editor(controller) -> None:
    """Close the controller's editor window, whatever is open in it and
    however unsaved."""
    window = controller.editors.window
    if window is None:
        return
    for page in window.pages:
        page.discard_unsaved_work()
    window.close()


# The real ones, for the tests that are about them: every other test gets a
# folder of its own, so that no test run sweeps -- or recovers into the home
# folder -- what another run or a real recording has there.
_REAL_RECORDING_TEMP_DIR = takes.recording_temp_dir
_REAL_RECOVERED_FOLDER = takes.recovered_folder


@pytest.fixture(autouse=True)
def _recording_folders_of_their_own(monkeypatch, tmp_path_factory):
    working = tmp_path_factory.mktemp("recording-temp")
    recovered = tmp_path_factory.mktemp("videos") / "Recovered"
    monkeypatch.setattr(takes, "recording_temp_dir", lambda: working)
    monkeypatch.setattr(takes, "recovered_folder", lambda: recovered)


@pytest.fixture
def make_controller():
    """Builds `AppController`s and closes every window each one opened
    (its overlay, its tray icon) at teardown.

    Overlay windows this file shows are otherwise left dangling past their
    test: they're real (if offscreen) top-level windows sharing this
    process's single `QApplication`, and a leftover one has been observed
    to disturb mouse/focus-dependent assertions in unrelated tests (e.g.
    test_overlay.py's hover tests) that happen to run later in the same
    session.
    """
    controllers = []

    def _make(
        registry,
        transport,
        monitor_geometries=None,
        geometry_provider=None,
        recorder_registry=None,
        disk_usage=shutil.disk_usage,
    ):
        controller = AppController(
            registry,
            transport,
            monitor_geometries=monitor_geometries,
            geometry_provider=geometry_provider,
            recorder_registry=recorder_registry,
            disk_usage=disk_usage,
        )
        controllers.append(controller)
        return controller

    yield _make

    for controller in controllers:
        if controller.overlay.window is not None:
            controller.overlay.window.close()
        close_editor(controller)
        # Same leak controllers gives overlays: a test that starts a
        # recording and never explicitly stops it would otherwise leave a
        # real top-level widget (the HUD) and a live QTimer behind for
        # whatever test runs next.
        controller.recording.termination.stop()
        if controller.recording.bar.widget is not None:
            controller.recording.bar.widget.close()
        if controller.recording.live.timer is not None:
            controller.recording.live.timer.stop()
        controller.tray.qt.hide()


class TestAppControllerCapture:
    def test_start_capture_opens_the_overlay_window(self, make_controller):
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        geometries = [QRectF(0, 0, 200, 200), QRectF(200, 0, 200, 200)]
        controller = make_controller(
            registry, FakeTransport(make_transport_state()), monitor_geometries=geometries
        )

        controller.start_capture()

        # A single OverlayWindow spanning the whole desktop, not one Overlay
        # per monitor -- the new overlay's own capture-mode popover is what
        # picks Region/Window/Full screen/Browser now, so nothing here
        # constructs the old editor.py window either.
        assert isinstance(controller.overlay.window, OverlayWindow)

    def test_warming_the_first_snip_shows_nothing_and_captures_nothing(
        self, make_controller
    ):
        backend = FakeCaptureBackend(make_capture_frame())
        captures = []
        capture = backend.capture
        backend.capture = lambda: captures.append(1) or capture()
        controller = make_controller(
            BackendRegistry([backend]), FakeTransport(make_transport_state())
        )
        before = set(QApplication.topLevelWidgets())

        controller.warm_first_snip()

        assert captures == []
        assert controller.overlay.window is None
        opened = [
            widget
            for widget in set(QApplication.topLevelWidgets()) - before
            if widget.isVisible()
        ]
        assert opened == []

    def test_warming_leaves_an_open_snip_alone(self, make_controller):
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        controller.start_capture()
        overlay = controller.overlay.window

        controller.warm_first_snip()

        assert controller.overlay.window is overlay
        assert overlay.isVisible()

    def test_a_snip_that_opens_quickly_is_timed_but_not_logged(
        self, make_controller, monkeypatch
    ):
        notes = []
        monkeypatch.setattr(log, "note", lambda message, **_: notes.append(message))
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        monkeypatch.setattr(timing, "_SLOW_SNIP_MS", 60_000)

        controller.start_capture()

        assert set(controller.snips.timing.last_ms) == {"capture", "overlay"}
        assert [note for note in notes if "slow snip" in note] == []

    def test_a_slow_snip_is_logged_with_where_the_time_went(
        self, make_controller, monkeypatch
    ):
        notes = []
        monkeypatch.setattr(log, "note", lambda message, **_: notes.append(message))
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        monkeypatch.setattr(timing, "_SLOW_SNIP_MS", 0)

        controller.start_capture()

        (note,) = [note for note in notes if "slow snip" in note]
        assert "reading the screen" in note
        assert "showing the overlay" in note

    def test_start_capture_reads_the_hint_bar_preference_fresh_from_settings(
        self, make_controller, monkeypatch
    ):
        # AC (SNX-78): toggling the hint-bar preference in Settings takes
        # effect on the very next snip, the same "read fresh, not cached at
        # startup" rule `_on_captured`'s own `load_review_window()` call
        # already follows for the after-capture behaviour.
        monkeypatch.setattr(setup_desktop, "load_hints_enabled", lambda cd=None: True)
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )

        controller.start_capture()

        assert controller.overlay.window.hints_enabled is True

    def test_start_capture_passes_the_controllers_geometry_provider_to_the_overlay(
        self, make_controller
    ):
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        provider = FakeGeometryProvider()
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
            geometry_provider=provider,
        )

        controller.start_capture()

        # Identity, not just type: proves the *injected* provider reached
        # the overlay rather than some default of OverlayWindow's own.
        assert controller.overlay.window._geometry_provider is provider

    def test_start_capture_prefetches_desktop_state_beside_the_screenshot(
        self, make_controller, monkeypatch
    ):
        order = []
        done = threading.Event()

        def prefetch(names, provider):
            order.append(("prefetch", provider))
            done.set()

        class OrderedBackend(FakeCaptureBackend):
            def capture(self):
                order.append(("capture", None))
                return super().capture()

        monkeypatch.setattr(platform.current, "prefetch_snip_state", prefetch)
        provider = FakeGeometryProvider()
        controller = make_controller(
            BackendRegistry([OrderedBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
            geometry_provider=provider,
        )

        controller.start_capture()

        assert done.wait(timeout=5)
        # Started with the controller's own provider, and before the capture
        # returned -- that is the whole point of asking early.
        assert ("prefetch", provider) in order
        assert any(kind == "capture" for kind, _ in order)

    def test_start_capture_defaults_to_the_controllers_own_geometry_provider(
        self, make_controller
    ):
        # No geometry_provider passed to make_controller: AppController
        # must have already resolved its own default (build_default_
        # geometry_provider(), typically UnsupportedGeometryProvider under
        # the test environment's non-X11 session) rather than leaving
        # OverlayWindow to fall back to a *different* default of its own --
        # the acceptance criterion is that AppController always decides
        # which provider is used, on every path.
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )

        controller.start_capture()

        assert controller.overlay.window._geometry_provider is controller.snips._geometry_provider

    def test_start_capture_passes_the_controllers_registry_to_the_overlay(self, make_controller):
        # OverlayWindow re-grabs through this same registry for its own
        # delayed capture (and Window/Full screen mode) -- an inert default
        # registry there could never actually re-capture anything.
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )

        controller.start_capture()

        assert controller.overlay.window._registry is registry

    def test_start_capture_is_a_noop_while_the_overlay_is_already_open(self, make_controller):
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        controller.start_capture()
        first_overlay = controller.overlay.window

        controller.start_capture()

        assert controller.overlay.window is first_overlay

    def test_start_capture_opens_a_new_overlay_once_the_previous_one_is_closed(
        self, make_controller
    ):
        # Proves the re-entrancy guard reads live visibility rather than
        # "an overlay was built at some point" -- otherwise a second Snip
        # after the first capture finished would stay stuck idle forever.
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        controller.start_capture()
        first_overlay = controller.overlay.window
        first_overlay.close()

        controller.start_capture()

        assert controller.overlay.window is not first_overlay
        assert isinstance(controller.overlay.window, OverlayWindow)

    def test_failed_capture_leaves_controller_idle(self, make_controller):
        registry = BackendRegistry([FailingCaptureBackend()])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )

        controller.start_capture()

        assert controller.overlay.window is None

    def test_failed_capture_reports_it_through_the_tray_icon(self, make_controller, monkeypatch):
        # Forces the "tray exists" branch regardless of what the machine
        # actually running the tests reports (typically False under the
        # offscreen platform tests run under) -- this test is specifically
        # about the tray-reporting path; the no-tray fallback has its own
        # test below.
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        registry = BackendRegistry([FailingCaptureBackend()])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )

        controller.start_capture()

        assert len(calls) == 1
        # The message body carries what actually failed, not a generic
        # "something went wrong" -- CaptureError.__str__ already collects
        # every backend's own failure per CLAUDE.md's "must not stop the
        # next one" rule, so surfacing it here is free.
        assert "failing" in calls[0][1]
        assert "capture failed" in calls[0][1]

        # The tray icon (and thus the resident process) is still alive and
        # usable after the failure, not torn down by it.
        assert controller.menu.snip_action.text() == "Snip"
        controller.start_capture()  # must not raise a second time


class TestPlaceRecordingHud:
    """SNX-123 ticket 8, reshaped by the recording-flow fixes:
    `place_recording_hud` is a pure function of plain `QRectF`/`QSize`
    values, unit-tested directly the same way test_recording.py tests
    `_rect_to_screen_pixels` -- no `QApplication` widgets involved.
    """

    HUD_SIZE = QSize(220, 44)
    SCREEN = QRectF(0, 0, 1000, 800)

    GAP = tokens.FlowMetric.BAR_OFFSET_Y

    def test_sits_centred_under_the_region_like_the_stills_bar(self):
        rect = QRectF(100, 300, 200, 150)

        result = place_recording_hud(rect, [self.SCREEN], self.HUD_SIZE)

        assert result is not None
        assert result.top() == round(rect.bottom() + self.GAP)
        assert result.left() == round(rect.center().x() - 220 / 2)

    def test_the_bar_follows_the_region(self):
        # It sat top-centre whatever the region, and was reported as the
        # thing to fix: "the controls should follow the region no like how
        # screenshotting works?"
        first = place_recording_hud(
            QRectF(300, 100, 200, 200), [self.SCREEN], self.HUD_SIZE
        )
        second = place_recording_hud(
            QRectF(600, 300, 250, 200), [self.SCREEN], self.HUD_SIZE
        )

        assert first is not None and second is not None
        assert (first.left(), second.left()) == (400 - 110, 725 - 110)
        assert first.top() != second.top()

    def test_a_region_against_an_edge_keeps_its_bar_on_the_screen(self):
        rect = QRectF(0, 300, 50, 50)

        result = place_recording_hud(rect, [self.SCREEN], self.HUD_SIZE)

        assert result is not None
        assert result.left() == 12

    def test_no_room_below_falls_back_to_top_centre(self):
        rect = QRectF(100, 600, 200, 190)

        result = place_recording_hud(rect, [self.SCREEN], self.HUD_SIZE)

        assert result is not None
        assert result.top() == round(self.SCREEN.top() + 12.0)
        assert result.left() == round(self.SCREEN.center().x() - 220 / 2)

    def test_a_full_screen_recording_still_gets_somewhere_to_arm_from(self):
        # This returned None before, which made "no pill in a full-screen
        # recording" true by construction. Arming needs a visible Start for
        # a full-screen recording as much as any other, so that rule moved
        # to `_start_recording_ui`, which takes the pill down at the moment
        # recording actually begins.
        result = place_recording_hud(None, [self.SCREEN], self.HUD_SIZE)

        assert result is not None
        assert result.top() == round(self.SCREEN.top() + 12.0)

    def test_moves_below_a_region_that_covers_the_top_of_the_screen(self):
        rect = QRectF(0, 0, 1000, 200)

        result = place_recording_hud(rect, [self.SCREEN], self.HUD_SIZE)

        assert result is not None
        assert result.top() == round(rect.bottom() + self.GAP)

    def test_never_overlaps_the_recorded_area(self):
        # The pill sitting inside the recording is the one thing top-centre
        # placement could newly get wrong, so it is checked across the
        # shapes that reach for the fallback rather than just one.
        for rect in (
            QRectF(0, 0, 1000, 200),
            QRectF(300, 0, 400, 100),
            QRectF(0, 0, 600, 60),
            QRectF(450, 30, 100, 500),
            QRectF(100, 300, 200, 150),
        ):
            result = place_recording_hud(rect, [self.SCREEN], self.HUD_SIZE)
            assert result is not None, rect
            assert not QRectF(result).intersects(rect), rect

    def test_never_lands_under_a_dock_along_the_bottom(self, monkeypatch):
        # Placed below a recorded area that covers the top-centre strip, the
        # bar used to be checked against the screen's real bottom edge,
        # which a fixed dock paints over. Small enough to sit on the
        # offscreen test screen at any scale factor, so `screenAt` finds it
        # and the platform is actually asked.
        screen = QRectF(0, 0, 500, 500)
        rect = QRectF(0, 0, 500, 420)
        monkeypatch.setattr(platform.current, "reserved_margins", lambda found: QMargins())
        assert place_recording_hud(rect, [screen], self.HUD_SIZE) is not None

        monkeypatch.setattr(
            platform.current, "reserved_margins", lambda found: QMargins(0, 0, 0, 71)
        )

        assert place_recording_hud(rect, [screen], self.HUD_SIZE) is None

    def test_a_whole_monitor_recording_puts_the_bar_on_another_monitor(self):
        # The bar is the only visible Stop. Recording a whole monitor
        # leaves no room for it on that monitor -- top-centre is inside the
        # recorded area and "below" falls off the bottom -- and a second
        # monitor is guaranteed unfilmed, because only one is recorded.
        # Without this a full-monitor recording had no Stop at all.
        second = QRectF(1000, 0, 1000, 800)
        recorded = self.SCREEN

        result = place_recording_hud(recorded, [self.SCREEN, second], self.HUD_SIZE)

        assert result is not None
        assert not QRectF(result).intersects(recorded)
        assert second.contains(QRectF(result))

    def test_it_prefers_the_nearest_unrecorded_monitor(self):
        # Nearest, so the Stop button turns up beside the recording rather
        # than three displays away where nobody looks.
        near = QRectF(1000, 0, 1000, 800)
        far = QRectF(9000, 0, 1000, 800)

        result = place_recording_hud(
            self.SCREEN, [self.SCREEN, far, near], self.HUD_SIZE
        )

        assert result is not None
        assert near.contains(QRectF(result))

    def test_a_monitor_the_recording_reaches_into_is_not_a_home_for_the_bar(self):
        # A recording spanning two displays makes the second one filmed
        # too, so it is no safer than the first.
        second = QRectF(1000, 0, 1000, 800)
        spanning = QRectF(500, 0, 1200, 800)

        result = place_recording_hud(
            spanning, [self.SCREEN, second], self.HUD_SIZE
        )

        if result is not None:
            assert not QRectF(result).intersects(spanning)

    def test_none_when_the_region_leaves_nowhere_to_put_it(self):
        rect = QRectF(0, 0, 1000, 800)

        assert place_recording_hud(rect, [self.SCREEN], self.HUD_SIZE) is None

    def test_none_without_any_monitor_geometry(self):
        assert place_recording_hud(QRectF(0, 0, 10, 10), [], self.HUD_SIZE) is None

    def test_uses_the_monitor_the_recording_is_actually_on(self):
        # Including one at negative coordinates, the arrangement this
        # project already tests against real multi-monitor hardware.
        left_monitor = QRectF(-1920, 0, 1920, 1080)
        rect = QRectF(-1500, 400, 300, 200)

        result = place_recording_hud(
            rect, [self.SCREEN, left_monitor], self.HUD_SIZE
        )

        assert result is not None
        assert left_monitor.contains(QRectF(result))
        assert result.top() == round(rect.bottom() + self.GAP)
        assert result.left() == round(rect.center().x() - 220 / 2)

    def test_falls_back_to_the_union_for_a_region_between_two_monitors(self):
        # A centre landing in the gap between two non-adjacent monitors
        # belongs to neither; the union is the only rect that contains it.
        right_monitor = QRectF(1200, 0, 1000, 800)
        rect = QRectF(1000, 100, 200, 200)

        result = place_recording_hud(
            rect, [self.SCREEN, right_monitor], self.HUD_SIZE
        )

        assert result is not None
        union = self.SCREEN.united(right_monitor)
        assert result.left() == round(union.center().x() - 220 / 2)


class FakeRecordingBackend(RecordingBackend):
    """Mirrors test_recording.py's own `FakeBackend` -- a small
    `RecordingBackend` implementation for exercising `AppController`'s
    recording seam without a real recorder, recording every `start()` call
    it receives rather than mocking the ABC.
    """

    def __init__(
        self,
        backend_name="fake",
        available=True,
        start_error=None,
        stop_error=None,
        can_pause=False,
        pause_result=True,
    ):
        self._name = backend_name
        self._available = available
        self._start_error = start_error
        self._stop_error = stop_error
        self.can_pause = can_pause
        # What pause() reports -- False is how a test drives the "Qt's own
        # pause() silently did nothing" case #87's toast exists for.
        self._pause_result = pause_result
        self.start_calls = []
        self.stop_calls = []
        self.pause_calls = []
        self.resume_calls = []

    def name(self):
        return self._name

    def is_available(self):
        return self._available

    def unavailable_reason(self):
        return None

    def start(self, rect, path):
        self.start_calls.append((rect, path))
        if self._start_error is not None:
            raise self._start_error
        # Honours the path it was handed, as WindowsRecorderBackend does;
        # GNOME's renaming is exercised in test_recording.py instead.
        return path

    def stop(self):
        self.stop_calls.append(True)
        if self._stop_error is not None:
            raise self._stop_error

    def pause(self):
        self.pause_calls.append(True)
        return self._pause_result

    def resume(self):
        self.resume_calls.append(True)


def _record(controller, rect, delay="No delay", after=None):
    """Arm a recording and press Start, the way a user does.

    Committing a selection only *arms* a recording (the pill's "Start
    recording" state); these tests are about what happens once one is
    genuinely running, so they go through both halves. The tests that are
    specifically about the gap between the two call the two methods
    directly instead.
    """
    if after is None:
        controller.recording.request(rect, delay)
    else:
        controller.recording.request(rect, delay, after)
    controller.recording.begin()


class TestAppControllerRecordingAudio:
    """The audio menu offers what the platform can record, and the choice
    reaches the recorder."""

    def _controller(self, make_controller, backend):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
        )

    def _platform_reasons(self, monkeypatch, reasons):
        monkeypatch.setattr(
            platform.current, "audio_source_unavailable_reason",
            lambda source: reasons.get(source, ""),
        )

    def test_menu_greys_each_source_with_its_own_reason(self, make_controller, monkeypatch):
        self._platform_reasons(monkeypatch, {"system": "no desktop sound"})
        opened = []

        class RecordingFlowMenu(FlowMenu):
            def __init__(self, rows, *args, **kwargs):
                opened.append(rows)
                super().__init__(rows, *args, **kwargs)

        monkeypatch.setattr(menus, "FlowMenu", RecordingFlowMenu)
        controller = self._controller(make_controller, FakeRecordingBackend())
        controller.recording.request(QRectF(10, 20, 300, 200), "No delay")

        controller.recording.menus.open_audio()

        reasons = {row[0]: row[4] for row in opened[0]}
        assert reasons == {"system": "no desktop sound", "mic": "", "off": ""}

    def test_the_chosen_source_reaches_the_backend(self, make_controller, monkeypatch):
        self._platform_reasons(monkeypatch, {})
        backend = FakeRecordingBackend()
        controller = self._controller(make_controller, backend)
        controller.recording.request(QRectF(10, 20, 300, 200), "No delay")
        controller.recording.audio.source = "mic"

        controller.recording.begin()

        assert backend.audio_source == "mic"

    def test_a_source_that_went_away_records_muted_instead_of_failing(
        self, make_controller, monkeypatch
    ):
        self._platform_reasons(monkeypatch, {"mic": "No microphone found"})
        backend = FakeRecordingBackend()
        controller = self._controller(make_controller, backend)
        controller.recording.request(QRectF(10, 20, 300, 200), "No delay")
        controller.recording.audio.source = "mic"

        controller.recording.begin()

        assert len(backend.start_calls) == 1
        assert backend.audio_source == "off"

    def test_the_last_source_is_what_the_next_recording_starts_with(
        self, make_controller, monkeypatch
    ):
        # Every recording used to start muted again, so sound was two
        # clicks away each time and easy to record without.
        self._platform_reasons(monkeypatch, {})
        # Whether this machine can record sound at all is the platform's
        # answer too (on Linux: is ffmpeg installed), so it is faked with
        # the per-source one rather than left to the runner.
        monkeypatch.setattr(platform.current, "records_audio", lambda: True)
        controller = self._controller(make_controller, FakeRecordingBackend())
        controller.recording.audio.source = "system"

        controller.recording.request(QRectF(10, 20, 300, 200), "No delay")

        assert controller.recording.audio.source == "system"
        assert controller.recording.bar.widget.audio_control().toolTip() == "Audio: System"

    def test_choosing_a_source_is_remembered_across_restarts(
        self, make_controller, monkeypatch
    ):
        self._platform_reasons(monkeypatch, {})
        chosen = []

        class ChoosingFlowMenu(FlowMenu):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                chosen.append(self)

            def open_clear_of(self, *args, **kwargs):
                pass

        monkeypatch.setattr(menus, "FlowMenu", ChoosingFlowMenu)
        controller = self._controller(make_controller, FakeRecordingBackend())
        assert controller.recording.audio.source == "off"
        controller.recording.request(QRectF(10, 20, 300, 200), "No delay")
        controller.recording.menus.open_audio()

        chosen[0].chosen.emit("system")

        assert setup_desktop.load_recording_audio() == "system"
        assert self._controller(
            make_controller, FakeRecordingBackend()
        ).recording.audio.source == "system"

    def test_a_remembered_source_that_went_away_shows_as_muted(
        self, make_controller, monkeypatch
    ):
        self._platform_reasons(monkeypatch, {"mic": "No microphone found"})
        controller = self._controller(make_controller, FakeRecordingBackend())
        controller.recording.audio.source = "mic"

        controller.recording.request(QRectF(10, 20, 300, 200), "No delay")

        assert controller.recording.audio.source == "off"

    def test_a_stored_source_nobody_knows_is_muted(self):
        setup_desktop._write_config("recording_audio", "loopback")

        assert setup_desktop.load_recording_audio() == "off"


class TestAppControllerRecording:
    """SNX-122: `_on_recording_requested` is app.py's half of "committing a
    selection on the recording side ... starts the recorder on that rect"
    -- `OverlayWindow._commit_selection`'s record branch is what calls it,
    covered from the overlay.py side in test_overlay.py's own
    `TestCommitToRecord`.
    """

    def test_committing_arms_and_the_start_press_begins_an_off_delay_recording(
        self, make_controller
    ):
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
        )
        rect = QRectF(10, 20, 300, 200)

        controller.recording.request(rect, "No delay")

        # Committing a selection only arms: nothing is recording yet, and
        # the pill is offering to start. This gap is the whole point --
        # there used to be no moment between choosing and recording, so
        # every recording opened with the user getting ready.
        assert backend.start_calls == []
        assert controller.recording.state.armed is not None
        assert controller.recording.bar.widget.state() == RecordingBar.READY

        controller.recording.begin()

        assert len(backend.start_calls) == 1
        started_rect, path = backend.start_calls[0]
        assert started_rect == rect
        # ticket 8's own seam: the backend that actually started, held
        # alongside the path it's writing to, for a later `.stop()`.
        # ticket 9 adds the third element: `after`, defaulted here since
        # this call only passed (rect, delay) -- see `_on_recording_requested`.
        assert controller.recording.state.active == (
            backend,
            path,
            tokens.RECORD_AFTER_DEFAULT,
        )

    def test_a_non_off_delay_counts_down_on_the_pill_before_starting(
        self, make_controller
    ):
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
        )

        controller.recording.request(QRectF(0, 0, 100, 100), "3s")

        # Armed, but not counting: the countdown belongs to Start, not to
        # committing the selection.
        assert backend.start_calls == []
        assert controller.recording.countdown._timer is None

        controller.recording.begin()

        assert backend.start_calls == []
        assert controller.recording.countdown._timer is not None
        assert controller.recording.bar.widget.state() == RecordingBar.COUNTING

        # Mirrors test_overlay.py's own `overlay._delay_timer.timeout.emit()`
        # convention for SNX-50's delayed capture -- firing the signal
        # directly rather than waiting out 3 real seconds.
        timer = controller.recording.countdown._timer
        for _ in range(3):
            timer.timeout.emit()

        assert len(backend.start_calls) == 1
        assert controller.recording.bar.widget.state() == RecordingBar.LIVE

    def test_a_recording_error_is_reported_through_the_tray(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend(start_error=RuntimeError("boom"))
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
        )
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )

        _record(controller, QRectF(0, 0, 100, 100), "No delay")

        assert len(calls) == 1
        assert "boom" in calls[0][1]
        assert controller.recording.state.active is None

    def test_a_recording_error_prints_on_stdout_with_no_tray_available(
        self, make_controller, monkeypatch, capsys
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False)
        )
        backend = FakeRecordingBackend(start_error=RuntimeError("boom"))
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
        )

        _record(controller, QRectF(0, 0, 100, 100), "No delay")

        assert "boom" in capsys.readouterr().out

    def test_a_recording_error_removes_the_placeholder_temp_file(self, make_controller):
        backend = FakeRecordingBackend(start_error=RuntimeError("boom"))
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
        )

        _record(controller, QRectF(0, 0, 100, 100), "No delay")

        # The path handed to `backend.start` is the placeholder tempfile
        # `_on_recording_requested` creates before calling it -- a start
        # that never happened shouldn't leave an empty file behind for
        # ticket 9 to trip over later.
        assert len(backend.start_calls) == 1
        _, path = backend.start_calls[0]
        assert not Path(path).exists()

    def test_a_second_commit_to_record_while_one_is_counting_down_is_refused(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
        )
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )

        controller.recording.request(QRectF(0, 0, 100, 100), "3s")
        controller.recording.begin()
        first_timer = controller.recording.countdown._timer
        _record(controller, QRectF(0, 0, 50, 50), "No delay")

        # The second request must not have clobbered the first countdown,
        # nor started a recording of its own.
        assert controller.recording.countdown._timer is first_timer
        assert backend.start_calls == []
        assert len(calls) == 1

        for _ in range(3):
            first_timer.timeout.emit()

        assert len(backend.start_calls) == 1
        assert backend.start_calls[0][0] == QRectF(0, 0, 100, 100)
        # The guard released once the countdown actually fired.
        assert controller.recording.countdown._timer is None

    def test_a_second_commit_to_record_while_one_is_active_is_refused(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
        )
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )

        _record(controller, QRectF(0, 0, 100, 100), "No delay")
        active = controller.recording.state.active
        _record(controller, QRectF(0, 0, 50, 50), "No delay")

        assert len(backend.start_calls) == 1
        assert controller.recording.state.active is active
        assert len(calls) == 1


class TestAppControllerArmingARecording:
    """The gap between "I have chosen what to record" and "it is
    recording", which did not exist before: committing a selection started
    a backend on the spot, so the opening seconds of every recording were
    of the user getting ready.
    """

    def _controller(self, make_controller, monkeypatch, geometries=None):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=geometries or [QRectF(0, 0, 800, 600)],
        )
        return controller, backend

    def test_the_pill_offers_to_start_and_names_the_action(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._controller(make_controller, monkeypatch)

        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")

        assert backend.start_calls == []
        assert controller.recording.bar.widget is not None
        assert controller.recording.bar.widget.state() == RecordingBar.READY
        # Legible without being told: the label says what a click does.
        assert "Record" in controller.recording.bar.widget._action._label

    def test_reselecting_removes_only_the_ready_recording(self, make_controller, monkeypatch):
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")
        path = Path(controller.recording.state.armed[3])
        assert path.exists()

        controller.recording.reselect()

        assert backend.start_calls == []
        assert controller.recording.state.armed is None
        assert controller.recording.bar.widget is None
        assert not path.exists()

    def test_clicking_the_pill_starts_an_armed_recording(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")

        controller.recording.bar.widget.startClicked.emit()

        assert len(backend.start_calls) == 1
        assert controller.recording.bar.widget.state() == RecordingBar.LIVE
        assert "Stop" in controller.recording.bar.widget._action._label

    def test_the_capture_hotkey_abandons_an_armed_recording_for_a_new_snip(
        self, make_controller, monkeypatch
    ):
        # It used to start the recording, on the reasoning that the hotkey
        # and the bar should agree. Wrong about which thing they agree on:
        # this shortcut means "give me a new snip" everywhere else, and a
        # user who drew the wrong region reaches for it to draw another.
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")

        controller.start_capture()

        assert backend.start_calls == []
        assert controller.recording.state.armed is None
        # And it does what it always means: a fresh snip is open.
        assert controller.overlay.window is not None

    def test_the_countdown_pill_counts_down_and_names_the_action(
        self, make_controller, monkeypatch
    ):
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "3s")

        controller.recording.begin()

        assert controller.recording.bar.widget.state() == RecordingBar.COUNTING
        assert "3" in controller.recording.bar.widget._action._label
        assert controller.recording.countdown._numeral is not None

        controller.recording.countdown._timer.timeout.emit()

        assert "2" in controller.recording.bar.widget._action._label

    def test_clicking_during_the_countdown_cancels_without_recording(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "3s")
        controller.recording.begin()
        _rect, _delay, _after, path = controller.recording.state.armed

        controller.recording.bar.widget.cancelClicked.emit()

        assert backend.start_calls == []
        assert controller.recording.state.armed is None
        assert controller.recording.countdown._timer is None
        assert controller.recording.bar.widget is None
        # The reserved temp file goes with it -- the next crash sweep
        # could not tell an abandoned reservation from a recording that
        # was genuinely cut short.
        assert not Path(path).exists()

    def test_the_hotkey_abandons_a_countdown_for_a_new_snip_too(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "3s")
        controller.recording.begin()

        controller.start_capture()

        assert backend.start_calls == []
        assert controller.recording.state.armed is None
        assert controller.recording.countdown._timer is None
        assert controller.overlay.window is not None

    def test_dismissing_the_overlay_abandons_the_armed_recording(
        self, make_controller, monkeypatch
    ):
        # The overlay holds the region a recording is being set up around,
        # so Esc is the user saying they do not want this one. Leaving it
        # armed left a bar offering to Record a region no longer on screen,
        # and a Record button that would have filmed it anyway.
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")
        assert controller.recording.bar.widget is not None

        controller.snips._on_dismissed()

        assert controller.recording.state.armed is None
        assert controller.recording.bar.widget is None
        assert backend.start_calls == []

    def test_a_second_start_press_does_not_stack_a_second_countdown(
        self, make_controller, monkeypatch
    ):
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "3s")
        controller.recording.begin()
        first_timer = controller.recording.countdown._timer

        controller.recording.begin()

        # A second timer would strand the first, still counting towards a
        # recording nothing holds a handle to.
        assert controller.recording.countdown._timer is first_timer

    def test_a_full_screen_recording_shows_the_pill_to_arm_then_hides_it(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._controller(make_controller, monkeypatch)

        controller.recording.request(None, "No delay")

        # Nothing is being captured yet, so a Start control is safe here --
        # and without one there would be no way to begin a full-screen
        # recording at all.
        assert controller.recording.bar.widget is not None
        assert controller.recording.bar.widget.state() == RecordingBar.READY

        controller.recording.begin()

        # The moment it could film itself, it goes; the tray tooltip
        # carries elapsed time from here, as it always did for this case.
        assert len(backend.start_calls) == 1
        assert controller.recording.bar.widget is None
        assert controller.tray.qt.toolTip() == "00:00"


class TestTheReadyBarPicksTheEnding:
    """The chip beside Record says what Stop will do with this recording,
    and its menu changes that for this recording alone -- the same ids the
    chooser's record side offers."""

    _controller = TestAppControllerArmingARecording._controller

    @pytest.fixture(autouse=True)
    def _no_real_ffmpeg(self, monkeypatch):
        # The GIF row asks whether a system ffmpeg exists; a test must never
        # run a real one.
        monkeypatch.setattr(gif, "system_ffmpeg", lambda: "/usr/bin/ffmpeg")

    @staticmethod
    def _open_destination_menu(controller):
        controller.recording.bar.widget.destinationMenuRequested.emit()
        menu = controller.recording.menus._menu
        assert menu is not None
        return menu

    def test_the_chip_shows_the_ending_the_chooser_handed_over(
        self, make_controller, monkeypatch
    ):
        controller, _backend = self._controller(make_controller, monkeypatch)

        controller.recording.request(QRectF(50, 50, 200, 150), "No delay", "save")

        assert controller.recording.bar.widget.destination() == "save"
        assert controller.recording.bar.widget._destination_chip.label() == "Save"

    def test_the_chip_offers_every_ending(self, make_controller, monkeypatch):
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")

        menu = self._open_destination_menu(controller)
        try:
            offered = [row[0] for row in menu._rows]
            assert offered == [row[0] for row in tokens.RECORD_DESTINATIONS]
            assert all(not row[4] for row in menu._rows)
        finally:
            menu.close()

    def test_choosing_an_ending_is_for_this_recording_only(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")
        stored = setup_desktop.load_recording_after()

        menu = self._open_destination_menu(controller)
        menu.chosen.emit("open")
        menu.close()

        assert controller.recording.state.armed[2] == "open"
        assert controller.recording.bar.widget._destination_chip.label() == "Open"
        # A per-recording override, never the user's setting.
        assert setup_desktop.load_recording_after() == stored

        controller.recording.bar.widget.startClicked.emit()

        assert len(backend.start_calls) == 1
        assert controller.recording.state.active[2] == "open"

    def test_every_ending_fits_its_menu(self, make_controller, monkeypatch):
        # Measured in the font actually in use, per CLAUDE.md: a note that
        # overruns is clipped mid-word rather than wrapped.
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")

        menu = self._open_destination_menu(controller)
        try:
            assert FlowMenu.fitting_width(menu._rows, 0) <= menu.width()
        finally:
            menu.close()

    def test_the_armed_delay_is_on_the_bar_and_follows_its_menu(
        self, make_controller, monkeypatch
    ):
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "3s")
        assert controller.recording.bar.widget._delay.value() == "3s"

        controller.recording.bar.widget.delayClicked.emit()
        menu = controller.recording.menus._menu
        menu.chosen.emit("10s")
        menu.close()

        assert controller.recording.state.armed[1] == "10s"
        assert controller.recording.bar.widget._delay.value() == "10s"

    def test_the_bar_is_glass_over_the_overlay_only_while_it_is_up(
        self, make_controller, monkeypatch
    ):
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.start_capture()
        overlay = controller.overlay.window
        assert overlay is not None and overlay.isVisible()

        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")
        assert controller.recording.bar.widget.glass.host() is overlay

        controller.recording.bar.widget.startClicked.emit()

        # Recording closed the overlay; what is behind the bar now is the
        # live desktop, not the frame it was blurring.
        assert controller.recording.bar.widget is not None
        assert controller.recording.bar.widget.glass.host() is None


class TestTheReadyBarFollowsTheRegion:
    """The recording bar sits under its region, as the stills bar does, and
    follows the region while its handles reframe it."""

    _controller = TestAppControllerArmingARecording._controller
    GAP = tokens.FlowMetric.BAR_OFFSET_Y

    def test_arming_puts_the_bar_under_the_region(self, make_controller, monkeypatch):
        controller, _backend = self._controller(make_controller, monkeypatch)

        controller.recording.request(QRectF(250, 50, 200, 150), "No delay")

        bar = controller.recording.bar.widget
        assert bar.geometry().top() == 200 + self.GAP
        assert abs(bar.geometry().center().x() - 350) <= 1

    def test_reframing_takes_the_bar_with_it(self, make_controller, monkeypatch):
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")

        controller.recording.reframe(QRectF(300, 200, 200, 150))

        bar = controller.recording.bar.widget
        assert bar.geometry().top() == 350 + self.GAP
        assert abs(bar.geometry().center().x() - 400) <= 1
        # And the reframed region is the one armed.
        assert controller.recording.state.armed[0] == QRectF(300, 200, 200, 150)

    def test_a_reframe_with_nowhere_clear_to_go_leaves_the_bar_be(
        self, make_controller, monkeypatch
    ):
        # Mid-drag, a bar that vanished whenever the region briefly covered
        # everything would flicker; it waits where it was.
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")
        before = controller.recording.bar.widget.geometry()

        controller.recording.reframe(QRectF(0, 0, 800, 600))

        assert controller.recording.bar.widget is not None
        assert controller.recording.bar.widget.geometry() == before

    def test_recording_a_region_the_bar_cannot_clear_takes_the_bar_down(
        self, make_controller, monkeypatch
    ):
        # The bar is placed for whatever the drag last passed through; what
        # is filmed is the region at Record. A bar inside that would be in
        # the recording, so it goes, and the tray note says how to stop.
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")
        controller.recording.reframe(QRectF(0, 0, 800, 600))

        controller.recording.bar.widget.startClicked.emit()

        assert len(backend.start_calls) == 1
        assert controller.recording.bar.widget is None

    def test_the_bar_stays_put_from_ready_to_live(self, make_controller, monkeypatch):
        # Rule 1: a bar must not shift sideways between stages.
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")
        ready = controller.recording.bar.widget.geometry()

        controller.recording.bar.widget.startClicked.emit()

        live = controller.recording.bar.widget.geometry()
        assert abs(live.center().x() - ready.center().x()) <= 1
        assert live.top() == ready.top()


class TestRecordingWhereWindowsCannotBePlaced:
    """Wayland: a window of snipux's own lands wherever the compositor puts
    it -- measured on GNOME 46, the outline's strips cascaded across the
    recorded region. So the ready bar lives inside the overlay, and once
    the overlay closes nothing of snipux's is on screen."""

    _controller = TestAppControllerArmingARecording._controller

    @pytest.fixture(autouse=True)
    def _wayland(self, monkeypatch):
        monkeypatch.setattr(platform.current, "places_windows", lambda: False)
        monkeypatch.setattr(
            platform.current, "show_recording_frame", lambda widgets: False
        )

    def _armed(self, make_controller, monkeypatch, delay="No delay"):
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.start_capture()
        assert controller.overlay.window is not None and controller.overlay.window.isVisible()
        controller.recording.request(QRectF(250, 50, 200, 150), delay)
        return controller, backend

    def test_the_ready_bar_is_inside_the_overlay(self, make_controller, monkeypatch):
        controller, _backend = self._armed(make_controller, monkeypatch)

        assert controller.recording.bar.widget.parentWidget() is controller.overlay.window

    def test_it_sits_under_the_region_in_the_overlays_own_coordinates(
        self, make_controller, monkeypatch
    ):
        controller, _backend = self._armed(make_controller, monkeypatch)
        bar = controller.recording.bar.widget
        local = controller.overlay.window.to_local_point(QPointF(350, 200 + tokens.FlowMetric.BAR_OFFSET_Y))

        assert abs(bar.geometry().center().x() - local.x()) <= 1
        assert bar.geometry().top() == round(local.y())

    def test_recording_runs_with_nothing_of_snipuxs_on_screen(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._armed(make_controller, monkeypatch)
        reports = []
        monkeypatch.setattr(controller.notices, "say", reports.append)

        controller.recording.bar.widget.startClicked.emit()

        assert len(backend.start_calls) == 1
        assert controller.recording.bar.widget is None
        assert not controller.recording.chrome.region_frame.is_showing()
        assert any("tray" in r for r in reports)

    def test_hyprland_promotes_the_embedded_bar_to_live_controls(
        self, make_controller, monkeypatch
    ):
        placements = []
        monkeypatch.setattr(
            platform.current,
            "place_recording_controls",
            lambda widget, point, size: (
                placements.append((widget, QPoint(point), QSize(size))) or True
            ),
        )
        controller, backend = self._armed(make_controller, monkeypatch)
        embedded = controller.recording.bar.widget

        embedded.startClicked.emit()

        assert len(backend.start_calls) == 1
        assert controller.recording.bar.widget is not None
        assert controller.recording.bar.widget is not embedded
        assert controller.recording.bar.widget.parentWidget() is None
        assert controller.recording.bar.widget.state() == RecordingBar.LIVE
        assert placements
        assert placements[-1][1].y() >= 0
        assert placements[-1][2].height() > 0

    def test_hyprland_maps_live_controls_before_the_overlay_handoff(
        self, make_controller, monkeypatch
    ):
        overlay_visible_at_placement = []

        def place(widget, point, size):
            overlay_visible_at_placement.append(
                controller.overlay.window is not None
                and controller.overlay.window.isVisible()
            )
            return True

        monkeypatch.setattr(
            platform.current, "place_recording_controls", place
        )
        controller, _backend = self._armed(make_controller, monkeypatch)

        controller.recording.bar.widget.startClicked.emit()

        assert overlay_visible_at_placement[0] is True
        assert controller.recording.bar.widget is not None
        assert controller.recording.bar.widget.isVisible()

    def test_hyprland_keeps_one_stable_boundary_while_recording(
        self, make_controller, monkeypatch
    ):
        frames = []
        monkeypatch.setattr(
            platform.current,
            "place_recording_controls",
            lambda widget, point, size: True,
        )
        monkeypatch.setattr(
            platform.current,
            "show_recording_frame",
            lambda widgets: frames.append(list(widgets)) or True,
        )
        monkeypatch.setattr(
            platform.current,
            "uses_single_recording_frame_window",
            lambda: True,
        )
        controller, backend = self._armed(make_controller, monkeypatch)

        controller.recording.bar.widget.startClicked.emit()

        assert len(backend.start_calls) == 1
        assert len(frames) == 1
        assert len(frames[0]) == 1
        assert all(edge._colour.alpha() > 0 for edge in frames[0])
        assert controller.recording.chrome.region_frame.is_showing()

    def test_hyprland_live_stop_reaches_the_backend(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            platform.current,
            "place_recording_controls",
            lambda widget, point, size: True,
        )
        controller, backend = self._armed(make_controller, monkeypatch)

        controller.recording.bar.widget.startClicked.emit()
        controller.recording.bar.widget.stopClicked.emit()

        assert backend.stop_calls == [True]

    def test_full_monitor_controls_move_to_an_unrecorded_output(
        self, make_controller, monkeypatch
    ):
        left = QRectF(0, 0, 800, 600)
        right = QRectF(800, 0, 800, 600)
        monkeypatch.setattr(
            platform.current, "active_screen_geometry", lambda: left.toRect()
        )
        placements = []
        monkeypatch.setattr(
            platform.current,
            "place_recording_controls",
            lambda widget, point, size: placements.append(QPoint(point)) or True,
        )
        controller, backend = self._controller(
            make_controller, monkeypatch, geometries=[left, right]
        )
        controller.start_capture()
        controller.recording.request(None, "No delay")

        controller.recording.bar.widget.startClicked.emit()

        assert len(backend.start_calls) == 1
        assert backend.start_calls[0][0] is None
        assert controller.recording.bar.widget is not None
        assert controller.recording.bar.widget.state() == RecordingBar.LIVE
        assert placements[-1].x() >= right.left()

    def test_the_countdown_is_the_bars_alone(self, make_controller, monkeypatch):
        controller, _backend = self._armed(make_controller, monkeypatch, delay="3s")

        controller.recording.begin()

        assert controller.recording.countdown._numeral is None
        assert "3" in controller.recording.bar.widget._action._label


class TestAppControllerRecordingHud:
    """SNX-123 ticket 8: the stop control, elapsed time and tray-icon
    state that come up while a recording is running, and go back down once
    it stops.
    """

    def _start_a_recording(
        self, make_controller, monkeypatch, rect, monitor_geometries=None
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=monitor_geometries,
        )
        _record(controller, rect, "No delay")
        return controller, backend

    def test_capture_hotkey_stops_an_active_recording_instead_of_starting_a_second_one(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            QRectF(50, 50, 200, 150),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )

        # start_capture() is the single funnel every "the user asked to
        # snip" path goes through (the tray's Snip action, the hotkey, a
        # forwarded --snip request) -- it must stop the recording rather
        # than open a second overlay on top of it.
        controller.start_capture()

        assert backend.stop_calls == [True]
        assert controller.recording.state.active is None
        assert controller.overlay.window is None

    def test_a_second_hotkey_press_mid_stop_is_a_noop(self, make_controller, monkeypatch):
        controller, backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            QRectF(50, 50, 200, 150),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        # Simulates a second WM_HOTKEY dispatched while `backend.stop()` is
        # still on the stack (see `_stopping_recording`'s own docstring) --
        # a real Windows backend's `stop()` pumps `processEvents()` while
        # it blocks, but nothing here needs a real Windows build to
        # reproduce the same re-entrant shape.
        controller.recording.state.stopping = True

        controller.start_capture()

        assert backend.stop_calls == []
        assert controller.overlay.window is None

    def test_a_second_hud_click_mid_stop_is_a_noop(self, make_controller, monkeypatch):
        controller, backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            QRectF(50, 50, 200, 150),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        # The same re-entrant shape `test_a_second_hotkey_press_mid_stop_is_a_noop`
        # covers for the hotkey path, but reached through the bar's own Stop
        # control rather than through `start_capture()` -- the guard has to
        # hold at both entry points, not just the one `start_capture()`
        # checks.
        #
        # Emitting the signal rather than synthesising a press: the control
        # is what turns a click into `stopClicked`, and the old version of
        # this test called `mousePressEvent(None)`, which the pill got away
        # with only because it ignored its event argument. A real QWidget
        # dereferences it.
        assert controller.recording.bar.widget is not None
        controller.recording.state.stopping = True

        controller.recording.bar.widget.stopClicked.emit()

        assert backend.stop_calls == []

    def test_recording_can_be_stopped_with_no_tray_icon_available(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(50, 50, 200, 150), "No delay")

        controller.start_capture()

        assert backend.stop_calls == [True]
        assert controller.recording.state.active is None

    def test_tray_icon_switches_to_the_recording_state_and_back(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            QRectF(50, 50, 200, 150),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        idle_key = controller.tray._idle_artwork.cacheKey()
        recording_key = controller.tray._recording_artwork.cacheKey()
        # The two icons must actually be distinct artwork, not the same
        # pixmap reused -- otherwise the assertions below would pass
        # vacuously.
        assert idle_key != recording_key

        assert controller.tray.qt.icon().cacheKey() == recording_key

        controller.recording.stop()

        assert controller.tray.qt.icon().cacheKey() == idle_key
        assert backend.stop_calls == [True]

    def test_elapsed_time_updates_the_tray_tooltip_and_hud_label(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 1000, 800)],
        )
        # One `time.monotonic()` call stamps `_recording_started_at`, a
        # second is the tick handler's own immediate call (so a recording
        # stopped inside the first second still showed 0:00 rather than
        # nothing), and a third is the explicit tick below -- 65 real
        # seconds later.
        clock = iter([100.0, 100.0, 165.0])
        monkeypatch.setattr(time, "monotonic", lambda: next(clock))

        _record(controller, QRectF(50, 50, 200, 150), "No delay")

        assert controller.tray.qt.toolTip() == "00:00"
        assert controller.recording.bar.widget is not None
        # The pill names the action, not just the time -- clicking it
        # stops the recording, and nothing used to say so.
        assert controller.recording.bar.widget._clock.text() == "00:00"
        assert controller.recording.bar.widget.state() == RecordingBar.LIVE

        controller.recording.live.tick()

        assert controller.tray.qt.toolTip() == "01:05"
        assert controller.recording.bar.widget._clock.text() == "01:05"

    def test_no_hud_for_a_full_screen_recording(self, make_controller, monkeypatch):
        controller, _backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            None,
            monitor_geometries=[QRectF(0, 0, 1000, 800)],
        )

        assert controller.recording.bar.widget is None

    def test_no_hud_when_there_is_no_room_for_one(self, make_controller, monkeypatch):
        # A tiny desktop with the recorded rect filling it entirely: no
        # side has room for a 150x44 pill plus its margin.
        controller, _backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            QRectF(0, 0, 100, 100),
            monitor_geometries=[QRectF(0, 0, 100, 100)],
        )

        assert controller.recording.bar.widget is None

    def test_elapsed_time_falls_back_to_stdout_with_no_tray_and_no_hud_room(
        self, make_controller, monkeypatch, capsys
    ):
        # Neither surface is available: no tray to hang a tooltip nobody
        # would see anyway, and (the same tiny, fully-filled desktop
        # `test_no_hud_when_there_is_no_room_for_one` uses) no room for the
        # HUD either. Elapsed time must still show up somewhere rather than
        # nowhere at all -- stdout is the same last-resort `_report_shortcut`
        # already uses for "no tray to hang a message on" (SNX-54).
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 100, 100)],
        )
        clock = iter([100.0, 100.0])
        monkeypatch.setattr(time, "monotonic", lambda: next(clock))

        _record(controller, QRectF(0, 0, 100, 100), "No delay")

        assert controller.recording.bar.widget is None
        assert "0:00" in capsys.readouterr().out

    def test_hud_is_placed_outside_the_recorded_rect(self, make_controller, monkeypatch):
        rect = QRectF(50, 50, 200, 150)
        controller, _backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            rect,
            monitor_geometries=[QRectF(0, 0, 1000, 800)],
        )

        assert controller.recording.bar.widget is not None
        hud_rect = QRectF(controller.recording.bar.widget.geometry())
        assert not hud_rect.intersects(rect)

    def test_stop_recording_ends_the_live_chrome_but_leaves_the_bar(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            QRectF(50, 50, 200, 150),
            monitor_geometries=[QRectF(0, 0, 1000, 800)],
        )
        hud = controller.recording.bar.widget
        timer = controller.recording.live.timer
        assert hud is not None
        assert timer is not None

        controller.recording.stop()

        # Everything that says "recording" stops: the clock, the tray
        # tooltip, the red outline round the region.
        assert controller.recording.live.timer is None
        assert not timer.isActive()
        assert controller.tray.qt.toolTip() == ""
        assert controller.recording.chrome.region_frame.is_showing() is False

        # The bar itself stays, saying what was produced and offering to
        # bin it -- see `_show_finished_bar`. It used to vanish here, which
        # left nothing on screen between "stop" and a toast that had
        # already gone.
        assert controller.recording.bar.widget is hud
        assert hud.state() == RecordingBar.DONE
        assert backend.stop_calls == [True]

    def test_the_bar_reads_saving_on_screen_before_the_recorder_is_stopped(
        self, make_controller, monkeypatch
    ):
        # stop() blocks until the file is finished -- seconds, for a paused
        # GNOME recording being joined. Whatever the bar shows when that
        # call begins is what it shows until it ends, so "Saving…" has to
        # have been painted by then, not merely asked for.
        controller, backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            QRectF(50, 50, 200, 150),
            monitor_geometries=[QRectF(0, 0, 1000, 800)],
        )
        hud = controller.recording.bar.widget
        painted = []
        real_paint = RecordingBar.paintEvent

        def paint(bar, event):
            painted.append(bar.state())
            real_paint(bar, event)

        monkeypatch.setattr(RecordingBar, "paintEvent", paint)
        seen_when_stop_began = []
        monkeypatch.setattr(
            backend,
            "stop",
            lambda: seen_when_stop_began.append((list(painted), hud._summary.text())),
        )

        controller.recording.stop()

        [(painted_before_stop, text)] = seen_when_stop_began
        assert RecordingBar.SAVING in painted_before_stop
        assert text == "Saving…"
        assert hud.state() == RecordingBar.DONE

    def test_stopping_recording_reports_a_backend_failure_without_raising(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend(stop_error=RuntimeError("boom"))
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(50, 50, 200, 150), "No delay")
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )

        controller.recording.stop()

        assert len(calls) == 1
        assert "boom" in calls[0][1]
        # Cleared even though the backend call failed -- the visible state
        # and the backend's actual state are reported independently.
        assert controller.recording.state.active is None
        assert controller.recording.state.stopping is False

    def test_stopping_with_nothing_recording_is_a_noop(self, make_controller):
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )

        controller.recording.stop()  # must not raise

        assert controller.recording.state.active is None


class _FakeClock:
    """A `time.monotonic` stand-in whose value only moves when a test
    moves it -- unlike a fixed `iter([...])`, every call between two
    explicit `.now =` assignments returns the same reading, so a test does
    not have to hand-count how many times application code happens to call
    `time.monotonic()` for a single moment to stay consistent.
    """

    def __init__(self, start: float = 100.0):
        self.now = start

    def __call__(self) -> float:
        return self.now


class TestAppControllerPauseRecording:
    """#87: the HUD's Pause control, wired to whichever backend
    actually started -- `RecordingBackend.can_pause` decides whether a
    click can do anything, and `pause()`'s own return value decides
    whether a backend that silently ignored the request gets believed.
    """

    def _start_a_recording(self, make_controller, monkeypatch, **backend_kwargs):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend(**backend_kwargs)
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(50, 50, 200, 150), "No delay")
        return controller, backend

    def test_the_control_is_greyed_when_the_backend_cannot_pause(
        self, make_controller, monkeypatch
    ):
        controller, _backend = self._start_a_recording(
            make_controller, monkeypatch, can_pause=False
        )

        assert controller.recording.bar.widget.pause_control()._enabled is False

    def test_the_control_is_live_when_the_backend_can_pause(
        self, make_controller, monkeypatch
    ):
        controller, _backend = self._start_a_recording(
            make_controller, monkeypatch, can_pause=True
        )

        assert controller.recording.bar.widget.pause_control()._enabled is True

    def test_clicking_pause_pauses_and_clicking_again_resumes(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._start_a_recording(
            make_controller, monkeypatch, can_pause=True
        )

        controller.recording.bar.widget.pauseClicked.emit()

        assert backend.pause_calls == [True]
        assert controller.recording.live.clock.is_paused is True
        # Still LIVE -- Pause is a control within the live state, not a
        # fifth one of its own.
        assert controller.recording.bar.widget.state() == RecordingBar.LIVE
        assert controller.recording.bar.widget._pause._label.startswith("Resume")

        controller.recording.bar.widget.pauseClicked.emit()

        assert backend.resume_calls == [True]
        assert controller.recording.live.clock.is_paused is False
        assert controller.recording.bar.widget._pause._label == "Pause"

    def test_a_backend_that_silently_ignores_pause_reports_a_toast_and_stays_live(
        self, make_controller, monkeypatch
    ):
        # Qt's own QMediaRecorder.pause() is allowed to do nothing where the
        # backend beneath it can't honour it -- WindowsRecorderBackend.pause()
        # checks recorderState() rather than trusting the call, and this is
        # that check's other half: still recording, said so, never shown as
        # paused.
        controller, backend = self._start_a_recording(
            make_controller, monkeypatch, can_pause=True, pause_result=False
        )
        messages = []
        monkeypatch.setattr(controller.notices, "say", messages.append)

        controller.recording.bar.widget.pauseClicked.emit()

        assert backend.pause_calls == [True]
        assert controller.recording.live.clock.is_paused is False
        assert controller.recording.bar.widget._pause._label == "Pause"
        assert controller.recording.bar.widget.state() == RecordingBar.LIVE
        assert messages == ["This recording can't be paused."]

    def test_a_click_with_nothing_recording_is_a_noop(self, make_controller):
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )

        controller.recording.live.toggle_pause()  # must not raise

        assert controller.recording.live.clock.is_paused is False

    def test_stopping_while_paused_behaves_exactly_as_it_does_while_live(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._start_a_recording(
            make_controller, monkeypatch, can_pause=True
        )
        controller.recording.bar.widget.pauseClicked.emit()

        controller.recording.stop()

        assert backend.stop_calls == [True]
        assert controller.recording.state.active is None

    def test_discarding_while_paused_behaves_exactly_as_it_does_while_live(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._start_a_recording(
            make_controller, monkeypatch, can_pause=True
        )
        controller.recording.bar.widget.pauseClicked.emit()

        controller.recording.discard()

        assert backend.stop_calls == [True]
        assert controller.recording.state.active is None


class _PiecesBackend(FakeRecordingBackend):
    """A recorder whose stop() cannot join what it recorded, as the Linux
    one's can fail to (#93): it hands the pieces back instead."""

    can_pause = True

    def __init__(self, parts_dir: Path):
        super().__init__()
        self.parts_dir = parts_dir
        self.discard_calls = []
        self.resume_error: Exception | None = None

    def stop(self):
        self.stop_calls.append(True)
        parts = []
        for index in (1, 2):
            part = self.parts_dir / f"piece{index}.webm"
            part.write_bytes(b"piece %d" % index)
            parts.append(str(part))
        raise RecordingPartsError("could not join", parts)

    def discard(self):
        self.discard_calls.append(True)

    def resume(self):
        if self.resume_error is not None:
            raise self.resume_error
        super().resume()


class TestARecordingInPieces:
    """The Linux recorder's pieces: kept when they cannot be joined,
    deleted as a whole on discard, and a failed resume stops rather than
    leaving nothing to resume."""

    def _start(self, make_controller, monkeypatch, tmp_path):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        parts_dir = tmp_path / "pieces"
        parts_dir.mkdir()
        backend = _PiecesBackend(parts_dir)
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay", "save")
        return controller, backend

    def test_pieces_that_cannot_be_joined_are_each_kept_in_the_recordings_folder(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _backend = self._start(make_controller, monkeypatch, tmp_path)
        reports = []
        monkeypatch.setattr(controller.notices, "say", reports.append)

        controller.recording.stop()

        kept = sorted(p.name for p in tmp_path.iterdir() if p.suffix == ".webm")
        assert len(kept) == 2
        assert kept[0].endswith("(part 1).webm") and kept[1].endswith("(part 2).webm")
        assert "saved separately" in reports[-1]
        assert controller.recording.state.active is None

    def test_discard_asks_the_recorder_to_throw_away_everything(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, backend = self._start(make_controller, monkeypatch, tmp_path)
        controller.recording.bar.widget.pauseClicked.emit()

        controller.recording.discard()

        assert backend.discard_calls == [True]
        assert backend.stop_calls == []

    def test_a_resume_that_fails_stops_and_keeps_what_was_recorded(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, backend = self._start(make_controller, monkeypatch, tmp_path)
        reports = []
        monkeypatch.setattr(controller.notices, "say", reports.append)
        controller.recording.bar.widget.pauseClicked.emit()
        backend.resume_error = RuntimeError("Shell refused")

        controller.recording.bar.widget.pauseClicked.emit()

        assert any("Resuming the recording failed" in r for r in reports)
        assert backend.stop_calls == [True]
        assert controller.recording.state.active is None


class TestAppControllerElapsedTimeExcludesPausedTime:
    def test_elapsed_freezes_while_paused_and_resumes_where_it_left_off(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend(can_pause=True)
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        clock = _FakeClock(100.0)
        monkeypatch.setattr(time, "monotonic", clock)

        _record(controller, QRectF(50, 50, 200, 150), "No delay")
        clock.now = 110.0  # 10s of real recording
        assert controller.recording.live.clock.elapsed_text() == "00:10"

        controller.recording.live.toggle_pause()
        clock.now = 114.0  # 4s pass while paused
        assert controller.recording.live.clock.elapsed_text() == "00:10"  # stopped, not moving

        controller.recording.live.toggle_pause()  # resume
        clock.now = 120.0  # 6s more recording
        assert controller.recording.live.clock.elapsed_text() == "00:16"  # 10 + 6, the 4 excluded

        assert backend.pause_calls == [True]
        assert backend.resume_calls == [True]

    def test_several_pause_resume_cycles_all_get_excluded(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend(can_pause=True)
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        clock = _FakeClock(0.0)
        monkeypatch.setattr(time, "monotonic", clock)

        _record(controller, QRectF(50, 50, 200, 150), "No delay")
        clock.now = 5.0
        controller.recording.live.toggle_pause()  # pause #1 at 5s recorded
        clock.now = 8.0  # 3s paused
        controller.recording.live.toggle_pause()  # resume
        clock.now = 13.0  # 5s more recording -- 10s recorded
        controller.recording.live.toggle_pause()  # pause #2
        clock.now = 20.0  # 7s paused
        controller.recording.live.toggle_pause()  # resume
        clock.now = 24.0  # 4s more recording -- 14s recorded

        assert controller.recording.live.clock.elapsed_text() == "00:14"


class TestAppControllerRecorderUnavailable:
    """A platform with nothing behind `build_recording_registry()` yet
    (macOS today) must not stop `AppController` from constructing -- the
    same "a failure must not stop the rest" rule
    `run_first_launch_setup`'s own `UnimplementedPlatformError` handling
    already follows for desktop integration, applied here (SNX-122).
    """

    def _raise_unimplemented(self):
        raise platform.UnimplementedPlatformError("macOS", "build_recording_registry")

    def test_construction_survives_an_unimplemented_recording_seam(self, monkeypatch):
        monkeypatch.setattr(
            platform.current, "build_recording_registry", self._raise_unimplemented
        )

        controller = AppController(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )
        try:
            assert controller.recording.recorders is None
        finally:
            controller.tray.qt.hide()

    def test_a_later_commit_to_record_reports_the_remembered_message(self, monkeypatch):
        monkeypatch.setattr(
            platform.current, "build_recording_registry", self._raise_unimplemented
        )
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        controller = AppController(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )
        try:
            _record(controller, QRectF(0, 0, 100, 100), "No delay")

            assert len(calls) == 1
            assert "macOS" in calls[0][1]
            assert "build_recording_registry" in calls[0][1]
        finally:
            controller.tray.qt.hide()


class TestAppControllerLandingRecording:
    """SNX-124 (recording.md ticket 9): what happens to the temp file once
    a recording actually stops.

    The two destinations are genuine alternatives now: "save" moves the
    file into the *recording* folder under the *recording* filename
    pattern, and "instant" copies to the clipboard and moves nothing.
    Landing used to move unconditionally and only then look at `after`, so
    "instant" did both -- and into the stills folder, under the stills
    pattern, which is how a video came to be called "Screenshot from
    ....mp4". These tests default to `after="save"` because that is the
    destination that lands anything at all.

    `_recordings_land_in_a_temp_folder` (this file's own autouse fixture)
    points `load_recording_folder()` at `tmp_path`; tests here read
    `tmp_path` directly to check what actually landed there.
    """

    def _start_a_recording(self, make_controller, monkeypatch, after="save"):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay", after)
        return controller, backend

    def test_stopping_moves_the_temp_file_into_the_save_folder(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, backend = self._start_a_recording(make_controller, monkeypatch)
        _rect, temp_path = backend.start_calls[0]

        controller.recording.stop()

        assert not Path(temp_path).exists()
        # Filtered to files: landing now also writes the Recent list (#85)
        # to config.json, and `_isolated_config` (conftest.py) happens to
        # nest that config directory under this same tmp_path.
        landed = [p for p in tmp_path.iterdir() if p.is_file()]
        assert len(landed) == 1
        assert landed[0].suffix == ".mp4"

    def test_the_landed_filename_matches_preview_filenames_own_computation(
        self, make_controller, monkeypatch, tmp_path
    ):
        # AC: the real filename is the same computation Settings' own
        # preview label renders, not a second, independent guess at it.
        #
        # Asserted by watching the call rather than by recomputing it after
        # the fact. `preview_filename` renders `datetime.now()` through a
        # pattern with seconds in it, so a second recomputation is a second
        # clock reading: this test used to fail whenever the clock ticked
        # between landing the file and checking it -- rarely, and only in a
        # full-suite run. Same family as SNX-126: a test that passes or
        # fails by something other than the code under it.
        produced = []
        real_preview_filename = setup_desktop.preview_filename

        def spy(folder, pattern, extension="png"):
            answer = real_preview_filename(folder, pattern, extension=extension)
            produced.append(answer)
            return answer

        monkeypatch.setattr(setup_desktop, "preview_filename", spy)
        controller, backend = self._start_a_recording(make_controller, monkeypatch)

        controller.recording.stop()

        # The actual recording, not config.json's own directory -- see the
        # note on test_stopping_moves_the_temp_file_into_the_save_folder.
        landed = next(p for p in tmp_path.iterdir() if p.is_file())
        assert produced, "landing never asked preview_filename for a name"
        assert landed == Path(produced[-1])

    def test_instant_copies_the_temp_file_and_lands_nothing(
        self, make_controller, monkeypatch, tmp_path
    ):
        # The inverse of what this file asserted before the two
        # destinations became real alternatives. Choosing the clipboard
        # must not also leave a file in the recordings folder -- that was
        # the whole complaint: a user picked "copy" and got a file too, in
        # a folder they were never shown.
        controller, backend = self._start_a_recording(
            make_controller, monkeypatch, after="instant"
        )
        _rect, temp_path = backend.start_calls[0]
        copied = []
        monkeypatch.setattr(output, "copy_file_to_clipboard", lambda path: copied.append(path))

        controller.recording.stop()

        assert [path.name for path in copied] == [Path(temp_path).name]
        assert copied[0].exists()
        assert list(tmp_path.iterdir()) == []

    def test_the_copy_toast_says_what_a_video_on_the_clipboard_can_do(
        self, make_controller, monkeypatch, tmp_path
    ):
        # Locked capture-flow handoff: Copy is not the same operation for a
        # recording. A still goes on as image data and pastes anywhere; a
        # video goes on as a file *reference* and does nothing in an image
        # editor or a text box. Reporting both as "Copied to the clipboard"
        # is true and useless -- it is what produced "looks like its in my
        # clip board but its hard to know that".
        controller, backend = self._start_a_recording(
            make_controller, monkeypatch, after="instant"
        )
        monkeypatch.setattr(output, "copy_file_to_clipboard", lambda path: None, lambda editor: None)
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *a, **k: calls.append(a)
        )

        controller.recording.stop()

        assert len(calls) == 1
        message = calls[0][1]
        assert "chat or folder" in message
        assert "Copied to clipboard" not in message

    def test_instant_leaves_the_copied_file_on_disk(
        self, make_controller, monkeypatch, tmp_path
    ):
        # copy_file_to_clipboard puts a *reference* on the clipboard, not
        # the video's bytes, so deleting the file after copying would hand
        # the user a clipboard entry that pastes nothing. "No file is
        # kept" means none in the recordings folder; the temp copy has to
        # outlive the copy itself, and the next startup's sweep is what
        # eventually takes it.
        controller, backend = self._start_a_recording(
            make_controller, monkeypatch, after="instant"
        )
        _rect, temp_path = backend.start_calls[0]
        copied = []
        monkeypatch.setattr(output, "copy_file_to_clipboard", copied.append)

        controller.recording.stop()

        assert copied[0].exists()
        assert copied[0].parent.parent == Path(temp_path).parent

    def test_save_performs_no_clipboard_action(self, make_controller, monkeypatch, tmp_path):
        controller, backend = self._start_a_recording(make_controller, monkeypatch)
        copied = []
        monkeypatch.setattr(output, "copy_file_to_clipboard", lambda path: copied.append(path))

        controller.recording.stop()

        assert copied == []
        # Filtered to files -- see the same note on
        # test_stopping_moves_the_temp_file_into_the_save_folder above.
        assert len([p for p in tmp_path.iterdir() if p.is_file()]) == 1

    def test_a_normal_stop_reports_the_landed_path_through_the_tray(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, backend = self._start_a_recording(make_controller, monkeypatch)
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )

        controller.recording.stop()

        assert len(calls) == 1
        # The actual recording, not config.json's own directory -- see the
        # note on test_stopping_moves_the_temp_file_into_the_save_folder.
        landed = next(p for p in tmp_path.iterdir() if p.is_file())
        assert str(landed) in calls[0][1]

    def test_a_failed_move_is_reported_not_raised(self, make_controller, monkeypatch):
        # Review finding: `shutil.move` into the save folder is a real
        # cross-filesystem copy whenever the two don't share a mount, which
        # needs free space precisely in the disk-exhaustion scenario ticket
        # 9 is about -- an `OSError` out of it must become a toast, not an
        # exception escaping a Qt slot (the HUD stop button, the hotkey
        # handler, or the disk-space tick itself).
        controller, backend = self._start_a_recording(make_controller, monkeypatch)
        monkeypatch.setattr(
            takes, "move_whole", lambda *a, **k: (_ for _ in ()).throw(OSError("No space left on device"))
        )
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )

        controller.recording.stop()  # must not raise

        assert len(calls) == 1
        assert "failed" in calls[0][1].lower()
        assert controller.recording.state.active is None
        assert controller.recording.state.stopping is False


class TestARecordingThatCouldNotLand:
    """The only copy of a recording is never deleted, and the message says
    where it is."""

    def _recording(self, make_controller, monkeypatch, backend=None, after="save"):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = backend or FakeRecordingBackend()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay", after)
        _backend, path, _after = controller.recording.state.active
        Path(path).write_bytes(b"the take")
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)
        return controller, Path(path), said

    def test_a_failed_stop_keeps_the_file_in_the_recordings_folder(
        self, make_controller, monkeypatch, tmp_path
    ):
        backend = FakeRecordingBackend(stop_error=RuntimeError("it died"))
        controller, temp, said = self._recording(make_controller, monkeypatch, backend)

        controller.recording.stop()

        (kept,) = tmp_path.glob("*.mp4")
        assert kept.read_bytes() == b"the take"
        assert not temp.exists()
        assert len(said) == 1 and str(kept) in said[0] and "it died" in said[0]

    def test_a_recordings_folder_that_refuses_is_fallen_back_from(
        self, make_controller, monkeypatch, tmp_path
    ):
        blocked = tmp_path / "a-file"
        blocked.write_text("not a folder")
        monkeypatch.setattr(
            setup_desktop, "load_recording_folder", lambda: blocked / "recordings"
        )
        controller, temp, said = self._recording(make_controller, monkeypatch)

        controller.recording.stop()

        (kept,) = takes.recovered_folder().iterdir()
        assert kept.read_bytes() == b"the take"
        assert len(said) == 1 and str(kept) in said[0]

    def test_with_nowhere_to_move_it_the_message_names_the_working_file(
        self, make_controller, monkeypatch
    ):
        controller, temp, said = self._recording(make_controller, monkeypatch)
        monkeypatch.setattr(
            takes, "move_whole",
            lambda *a: (_ for _ in ()).throw(OSError("no space left")),
        )

        controller.recording.stop()

        assert temp.read_bytes() == b"the take"
        assert len(said) == 1 and str(temp) in said[0]

    def test_a_clipboard_that_refuses_still_leaves_a_recording(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _temp, said = self._recording(
            make_controller, monkeypatch, after="instant"
        )
        def refuse(path):
            raise RuntimeError("no clipboard")
        monkeypatch.setattr(output, "copy_file_to_clipboard", refuse)

        controller.recording.stop()

        (kept,) = tmp_path.glob("*.mp4")
        assert kept.read_bytes() == b"the take"
        assert str(kept) in said[0]

    def test_a_second_recording_of_the_same_name_does_not_replace_the_first(
        self, make_controller, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(
            setup_desktop, "load_recording_filename_pattern", lambda: "clip"
        )
        for content in (b"first", b"second"):
            controller, temp, _said = self._recording(make_controller, monkeypatch)
            temp.write_bytes(content)
            controller.recording.stop()

        assert (tmp_path / "clip.mp4").read_bytes() == b"first"
        assert (tmp_path / "clip (2).mp4").read_bytes() == b"second"

    def test_a_pattern_naming_a_folder_gets_one(
        self, make_controller, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(
            setup_desktop, "load_recording_filename_pattern", lambda: "week/clip"
        )
        controller, _temp, _said = self._recording(make_controller, monkeypatch)

        controller.recording.stop()

        assert (tmp_path / "week" / "clip.mp4").read_bytes() == b"the take"

    def test_a_pattern_strftime_refuses_falls_back_to_the_recording_default(
        self, make_controller, monkeypatch, tmp_path
    ):
        real = setup_desktop.preview_filename

        def windows(folder, pattern, extension="png"):
            if pattern == "%!":
                raise ValueError("Invalid format string")
            return real(folder, pattern, extension=extension)

        monkeypatch.setattr(setup_desktop, "preview_filename", windows)
        monkeypatch.setattr(
            setup_desktop, "load_recording_filename_pattern", lambda: "%!"
        )
        controller, _temp, _said = self._recording(make_controller, monkeypatch)

        controller.recording.stop()

        (kept,) = tmp_path.glob("*.mp4")
        assert kept.name.startswith("Recording")

    def test_a_move_between_disks_never_leaves_half_a_file(self, monkeypatch, tmp_path):
        source = tmp_path / "take.mp4"
        source.write_bytes(b"the take")
        destination = tmp_path / "kept.mp4"

        def across(*_args):
            raise OSError(errno.EXDEV, "cross-device link")

        def full(_source, target):
            Path(target).write_bytes(b"th")
            raise OSError(errno.ENOSPC, "no space left")

        monkeypatch.setattr(os, "rename", across)
        with monkeypatch.context() as patch:
            patch.setattr(shutil, "copy2", full)
            with pytest.raises(OSError):
                takes.move_whole(source, destination)
        assert source.read_bytes() == b"the take"
        assert [path.name for path in tmp_path.iterdir()] == ["take.mp4"]

        takes.move_whole(source, destination)
        assert destination.read_bytes() == b"the take"
        assert not source.exists()


class _FakeFfmpegExporter(QObject):
    """Stands in for `player.FfmpegExporter`: records what it was built
    with and finishes synchronously the moment `start()` is called, rather
    than spawning a real ffmpeg -- exactly the "faked ffmpeg" the player's
    own tests already use `export_availability(..., ffmpeg=...)` for,
    applied to the one piece of this feature that is genuinely async.
    """

    progressed = pyqtSignal(float)
    finished = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(
        self, source, destination, state, format_id, *, muted, binary, **_kwargs
    ):
        super().__init__()
        self.source = Path(source)
        self.destination = Path(destination)
        self.state = state
        self.format_id = format_id
        self.muted = muted
        self.binary = binary

    def start(self):
        self.destination.write_bytes(b"not really a gif, but bytes are bytes")
        self.finished.emit(str(self.destination))


class TestAppControllerLandingRecordingAsGif:
    """SNX-86: "gif" is `_land_recording`'s asynchronous sibling --
    `AppController._land_recording_as_gif` -- since converting even a short
    clip takes real seconds and cannot freeze the tray the way every other
    destination's plain `shutil.move` does not.
    """

    def _start_a_gif_recording(self, make_controller, monkeypatch, tmp_path):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay", "gif")
        _rect, temp_path = backend.start_calls[0]
        Path(temp_path).write_bytes(b"stand-in recording, not a real webm")
        return controller, Path(temp_path)

    def test_the_conversion_goes_through_the_players_own_exporter(
        self, make_controller, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(gif, "system_ffmpeg", lambda: "/usr/bin/ffmpeg")
        monkeypatch.setattr(gif, "FfmpegExporter", _FakeFfmpegExporter)
        controller, temp_path = self._start_a_gif_recording(
            make_controller, monkeypatch, tmp_path
        )

        controller.recording.stop()

        # Files only: the Recent list is kept in a folder in here too.
        landed = next(p for p in tmp_path.iterdir() if p.is_file())
        assert landed.suffix == ".gif"
        assert landed.exists()
        # The raw recording was only ever staging for the GIF, so it is
        # discarded once the GIF has actually landed.
        assert not temp_path.exists()

    def test_the_landed_name_follows_the_recording_filename_pattern(
        self, make_controller, monkeypatch, tmp_path
    ):
        # Same AC as `save`'s own naming test: the real filename is the one
        # computation `preview_filename` does, not a second guess at it,
        # watched rather than recomputed for the reason that test explains.
        monkeypatch.setattr(gif, "system_ffmpeg", lambda: "/usr/bin/ffmpeg")
        monkeypatch.setattr(gif, "FfmpegExporter", _FakeFfmpegExporter)
        produced = []
        real_preview_filename = setup_desktop.preview_filename

        def spy(folder, pattern, extension="png"):
            answer = real_preview_filename(folder, pattern, extension=extension)
            produced.append(answer)
            return answer

        monkeypatch.setattr(setup_desktop, "preview_filename", spy)
        controller, _temp_path = self._start_a_gif_recording(
            make_controller, monkeypatch, tmp_path
        )

        controller.recording.stop()

        # Files only: the Recent list is kept in a folder in here too.
        landed = next(p for p in tmp_path.iterdir() if p.is_file())
        assert produced, "landing as gif never asked preview_filename for a name"
        assert landed == Path(produced[-1])
        assert landed.suffix == ".gif"

    def test_without_ffmpeg_it_is_made_all_the_same(
        self, make_controller, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(gif, "system_ffmpeg", lambda: None)
        monkeypatch.setattr(
            gif, "GifExporter",
            lambda source, destination, state: _FakeFfmpegExporter(
                source, destination, state, "gif", muted=True, binary=""
            ),
        )
        controller, temp_path = self._start_a_gif_recording(
            make_controller, monkeypatch, tmp_path
        )

        controller.recording.stop()

        # Files only: the Recent list is kept in a folder in here too.
        landed = next(p for p in tmp_path.iterdir() if p.is_file())
        assert landed.suffix == ".gif"
        assert not temp_path.exists()


class _SlowFfmpegExporter(_FakeFfmpegExporter):
    """One that is still converting until the test says otherwise."""

    made: list = []

    def start(self):
        type(self).made.append(self)
        self.cancelled = False

    def cancel(self):
        self.cancelled = True


class TestAGifThatIsNotMade:
    """The recording a GIF was to be made from is the only copy of it."""

    @pytest.fixture(autouse=True)
    def _ffmpeg(self, monkeypatch):
        _SlowFfmpegExporter.made = []
        monkeypatch.setattr(gif, "system_ffmpeg", lambda: "/usr/bin/ffmpeg")
        monkeypatch.setattr(gif, "FfmpegExporter", _SlowFfmpegExporter)
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )

    def _stopped(self, make_controller, monkeypatch, controller=None):
        controller = controller or make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([FakeRecordingBackend()]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay", "gif")
        _backend, path, _after = controller.recording.state.active
        Path(path).write_bytes(b"the take")
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)
        controller.recording.stop()
        return controller, Path(path), said

    def test_a_failed_conversion_saves_the_recording_instead(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, temp, said = self._stopped(make_controller, monkeypatch)

        _SlowFfmpegExporter.made[0].failed.emit("it broke")

        (kept,) = tmp_path.glob("*.mp4")
        assert kept.read_bytes() == b"the take"
        assert len(said) == 1 and "it broke" in said[0] and str(kept) in said[0]
        assert controller.recording.gifs._landings == []

    def test_a_folder_that_cannot_be_made_does_not_leave_the_bar_saving(
        self, make_controller, monkeypatch, tmp_path
    ):
        blocked = tmp_path / "a-file"
        blocked.write_text("not a folder")
        monkeypatch.setattr(
            setup_desktop, "load_recording_folder", lambda: blocked / "recordings"
        )

        controller, _temp, said = self._stopped(make_controller, monkeypatch)

        assert controller.recording.bar.widget is None
        (kept,) = takes.recovered_folder().iterdir()
        assert kept.read_bytes() == b"the take"
        assert str(kept) in said[0]

    def test_a_finished_gif_is_in_recent(self, make_controller, monkeypatch, tmp_path):
        self._stopped(make_controller, monkeypatch)
        exporter = _SlowFfmpegExporter.made[0]
        exporter.destination.write_bytes(b"gif")

        exporter.finished.emit(str(exporter.destination))

        recent = [Path(path) for path in setup_desktop.load_recent_captures()]
        assert exporter.destination in recent

    def test_a_second_one_while_the_first_converts_loses_neither(
        self, make_controller, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(
            setup_desktop, "load_recording_filename_pattern", lambda: "clip"
        )
        controller, _temp, _said = self._stopped(make_controller, monkeypatch)
        self._stopped(make_controller, monkeypatch, controller)
        first, second = _SlowFfmpegExporter.made

        assert first.destination != second.destination
        for exporter in (first, second):
            exporter.destination.write_bytes(b"gif")
            exporter.finished.emit(str(exporter.destination))
        assert len(list(tmp_path.glob("*.gif"))) == 2
        assert output._promised_paths == set()

    def test_quitting_meanwhile_saves_the_recording(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _temp, said = self._stopped(make_controller, monkeypatch)

        controller.finish_recording_work()

        assert _SlowFfmpegExporter.made[0].cancelled
        (kept,) = tmp_path.glob("*.mp4")
        assert kept.read_bytes() == b"the take"


class _TroubledBackend(FakeRecordingBackend):
    """A recorder with something to say, and parts to hand over."""

    def __init__(self, *, pause_error=None, warnings=(), parts=(), sound=()):
        error = RecordingPartsError("Shell stopped", parts, sound) if parts else None
        super().__init__(can_pause=True, stop_error=error)
        self._pause_error = pause_error
        self.warnings = list(warnings)

    def pause(self):
        if self._pause_error is not None:
            raise self._pause_error
        return super().pause()

    def take_warning(self):
        return self.warnings.pop(0) if self.warnings else None


class TestARecorderInTrouble:
    def _recording(self, make_controller, monkeypatch, backend):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay", "save")
        _backend, path, _after = controller.recording.state.active
        Path(path).write_bytes(b"the take")
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)
        return controller, said

    def test_a_pause_that_raises_stops_and_keeps_the_recording(
        self, make_controller, monkeypatch, tmp_path
    ):
        # It raised out of the slot: the bar went on counting a recording
        # that had ended, and every later press raised again.
        backend = _TroubledBackend(pause_error=RuntimeError("Shell said no"))
        controller, said = self._recording(make_controller, monkeypatch, backend)

        controller.recording.live.toggle_pause()

        assert backend.stop_calls == [True]
        assert controller.recording.state.active is None
        assert len(list(tmp_path.glob("*.mp4"))) == 1
        assert "Shell said no" in said[0]

    def test_a_warning_is_shown_as_it_happens(self, make_controller, monkeypatch):
        backend = _TroubledBackend(warnings=["The sound stopped."])
        controller, said = self._recording(make_controller, monkeypatch, backend)
        backend.warnings = ["The sound stopped."]

        controller.recording.live.tick()
        controller.recording.live.tick()

        assert said == ["The sound stopped."]

    def test_a_warning_from_the_stop_is_shown_too(self, make_controller, monkeypatch):
        backend = _TroubledBackend()
        controller, said = self._recording(make_controller, monkeypatch, backend)
        backend.warnings = ["The recording is silent."]

        controller.recording.stop()

        assert "The recording is silent." in said

    def test_the_one_piece_of_a_stop_that_failed_is_kept_with_its_sound(
        self, make_controller, monkeypatch, tmp_path
    ):
        pieces = tmp_path / "pieces"
        pieces.mkdir()
        video, sound = pieces / "rec.webm", pieces / "rec.mp4.audio1.mka"
        video.write_bytes(b"picture")
        sound.write_bytes(b"sound")
        backend = _TroubledBackend(parts=[str(video)], sound=[str(sound)])
        controller, said = self._recording(make_controller, monkeypatch, backend)

        controller.recording.stop()

        (kept,) = tmp_path.glob("*.webm")
        (heard,) = tmp_path.glob("*.mka")
        assert (kept.read_bytes(), heard.read_bytes()) == (b"picture", b"sound")
        assert heard.stem == f"{kept.stem} (sound)"
        assert len(said) == 1
        assert str(kept) in said[0] and "Shell stopped" in said[0]

    def test_pieces_go_to_the_recovered_folder_when_theirs_refuses(
        self, make_controller, monkeypatch, tmp_path
    ):
        blocked = tmp_path / "a-file"
        blocked.write_text("not a folder")
        monkeypatch.setattr(
            setup_desktop, "load_recording_folder", lambda: blocked / "recordings"
        )
        pieces = tmp_path / "pieces"
        pieces.mkdir()
        parts = [pieces / "one.webm", pieces / "two.webm"]
        for part in parts:
            part.write_bytes(part.name.encode())
        backend = _TroubledBackend(parts=[str(part) for part in parts])
        controller, said = self._recording(make_controller, monkeypatch, backend)

        controller.recording.stop()

        kept = sorted(path.read_bytes() for path in takes.recovered_folder().iterdir())
        assert kept == [b"one.webm", b"two.webm"]
        assert str(takes.recovered_folder()) in said[0]

    def test_pieces_do_not_replace_those_of_an_earlier_recording(
        self, make_controller, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(
            setup_desktop, "load_recording_filename_pattern", lambda: "clip"
        )
        (tmp_path / "clip (part 1).webm").write_bytes(b"earlier")
        pieces = tmp_path / "pieces"
        pieces.mkdir()
        parts = [pieces / "one.webm", pieces / "two.webm"]
        for part in parts:
            part.write_bytes(b"new")
        backend = _TroubledBackend(parts=[str(part) for part in parts])
        controller, _said = self._recording(make_controller, monkeypatch, backend)

        controller.recording.stop()

        assert (tmp_path / "clip (part 1).webm").read_bytes() == b"earlier"
        assert (tmp_path / "clip (part 1) (2).webm").read_bytes() == b"new"


class TestQuittingWhileRecording:
    """Quit, an update and the session ending all used to leave the only
    copy of the recording for the next launch to delete."""

    @pytest.fixture(autouse=True)
    def _no_real_quit(self, monkeypatch):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        self.quits = []
        monkeypatch.setattr(
            QApplication, "quit", lambda *_: self.quits.append(True), raising=False
        )

    def _recording(self, make_controller, monkeypatch, after="save", backend=None):
        backend = backend or FakeRecordingBackend()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay", after)
        _backend, path, _after = controller.recording.state.active
        Path(path).write_bytes(b"the take")
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)
        return controller, backend, said

    @pytest.mark.parametrize("after", ["save", "instant", "open", "gif"])
    def test_the_recording_is_stopped_and_saved_first(
        self, make_controller, monkeypatch, tmp_path, after
    ):
        # Whatever it was for: a clipboard, a player and a conversion all
        # end with the process.
        copied = []
        monkeypatch.setattr(output, "copy_file_to_clipboard", copied.append)
        controller, backend, said = self._recording(make_controller, monkeypatch, after)

        controller.quit()

        assert backend.stop_calls == [True]
        (kept,) = tmp_path.glob("*.mp4")
        assert kept.read_bytes() == b"the take"
        assert copied == [] and controller.editors.players == []
        assert self.quits == [True]

    def test_the_session_ending_saves_it_too_and_only_once(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, backend, _said = self._recording(make_controller, monkeypatch)

        controller.finish_recording_work()
        controller.finish_recording_work()

        assert backend.stop_calls == [True]
        assert len(list(tmp_path.glob("*.mp4"))) == 1

    def test_the_next_recording_goes_where_it_is_asked_to(
        self, make_controller, monkeypatch, tmp_path
    ):
        # Quit can be refused, by a window with work to lose.
        controller, _backend, _said = self._recording(make_controller, monkeypatch)
        controller.quit()
        copied = []
        monkeypatch.setattr(output, "copy_file_to_clipboard", copied.append)
        _record(controller, QRectF(0, 0, 100, 100), "No delay", "instant")

        controller.recording.stop()

        assert len(copied) == 1

    def test_a_recorder_still_starting_is_stopped_and_saved(
        self, make_controller, monkeypatch, tmp_path
    ):
        class _SlowStart(FakeRecordingBackend):
            starts_off_thread = True

            def __init__(self):
                super().__init__()
                self.entered = threading.Event()
                self.release = threading.Event()

            def start(self, rect, path):
                self.entered.set()
                self.release.wait(20)
                Path(path).write_bytes(b"the take")
                return super().start(rect, path)

        backend = _SlowStart()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )

        def quit_meanwhile():
            if not backend.entered.is_set():
                return
            poll.stop()
            controller.quit()
            # What the real quit() does to the loop waiting on the worker.
            # Not `exit()`: it also ends every loop any later test starts.
            loops[-1].quit()
            backend.release.set()

        loops = []

        class _Loop(QEventLoop):
            def __init__(self):
                super().__init__()
                loops.append(self)

        # A class, so the flags read off it are still there.
        monkeypatch.setattr(workers, "QEventLoop", _Loop)

        poll = QTimer()
        poll.setInterval(5)
        poll.timeout.connect(quit_meanwhile)
        poll.start()
        _record(controller, QRectF(0, 0, 100, 100), "No delay", "save")

        assert backend.stop_calls == [True], "left a recorder running"
        assert [path.read_bytes() for path in tmp_path.glob("*.mp4")] == [b"the take"]

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
    def test_being_told_to_go_saves_it(self, make_controller, monkeypatch, tmp_path):
        controller, backend, _said = self._recording(make_controller, monkeypatch)

        os.kill(os.getpid(), signal.SIGTERM)
        deadline = time.monotonic() + 10
        while not self.quits and time.monotonic() < deadline:
            QApplication.processEvents()

        assert backend.stop_calls == [True] and self.quits
        assert signal.getsignal(signal.SIGTERM) is signal.SIG_DFL

    def test_an_update_installs_itself_once_it_is_over(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _backend, said = self._recording(make_controller, monkeypatch)
        installed = []
        monkeypatch.setattr(
            platform.current, "install_update", installed.append, raising=False
        )
        update = tmp_path / "Snipux.AppImage"

        controller.update_installer.on_downloaded(update)
        controller.update_installer._install_waiting()
        controller.update_installer.install_available()

        assert installed == [] and controller.update_installer._timer.isActive()
        assert len(said) == 2 and all("recording is running" in line for line in said)

        controller.recording.stop()
        controller.recording.finished.close()
        controller.update_installer._install_waiting()

        assert installed == [update] and not controller.update_installer._timer.isActive()

    def test_a_waiting_update_lets_the_editor_be(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _backend, _said = self._recording(make_controller, monkeypatch)
        installed = []
        monkeypatch.setattr(
            platform.current, "install_update", installed.append, raising=False
        )
        controller.update_installer.on_downloaded(tmp_path / "Snipux.AppImage")
        controller.recording.stop()
        controller.recording.finished.close()
        controller.open_editor()

        controller.update_installer._install_waiting()
        assert installed == []

        controller.update_installer.install_available()
        assert len(installed) == 1, "asked for again, it does not wait"
        close_editor(controller)


class TestTheBarStaysUpAfterARecordingLands:
    """What replaces the handoff's stage 6.

    The handoff asks the user to confirm a destination after stopping.
    This does not: the destination was chosen in the chooser before
    recording started, and asking again is asking twice -- the common case
    is record, stop, paste, and a click in the middle of that is friction
    on the path most used. What is kept is the other half of stage 6:
    seeing what you got, and being able to bin a bad take without going to
    find the file.
    """

    def _stopped_recording(self, make_controller, monkeypatch, tmp_path):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay", "save")
        _backend, path, _after = controller.recording.state.active
        Path(path).write_bytes(b"x" * 2_200_000)  # so the summary has a size
        controller.recording.stop()
        return controller, backend

    def test_the_file_still_lands_without_a_second_click(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _backend = self._stopped_recording(
            make_controller, monkeypatch, tmp_path
        )

        landed = list(tmp_path.glob("*.mp4")) + list(tmp_path.glob("*.webm"))
        assert landed, f"nothing landed in {tmp_path}"
        assert controller.recording.finished.landed is not None

    def test_the_bar_appears_for_copy_too_not_just_save(
        self, make_controller, monkeypatch, tmp_path
    ):
        # Copy is the *default* destination, and it used to return nothing
        # from landing -- so the finished bar never appeared for the
        # destination most recordings actually use, which is how it came to
        # be reported as not working at all.
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        monkeypatch.setattr(output, "copy_file_to_clipboard", lambda path: None, lambda editor: None)
        backend = FakeRecordingBackend()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay", "instant")
        _b, path, _a = controller.recording.state.active
        Path(path).write_bytes(b"x" * 1_048_576)

        controller.recording.stop()

        assert controller.recording.bar.widget is not None
        assert controller.recording.bar.widget.state() == RecordingBar.DONE
        summary = controller.recording.bar.widget._summary.text()
        # "copied", not a container: the file is in the temp dir and the
        # clipboard holds a reference, so naming a folder the user could go
        # and look in would be a lie.
        assert "copied" in summary
        assert "1.0 MB" in summary

    def test_the_region_is_outlined_while_recording_and_not_after(
        self, make_controller, monkeypatch, tmp_path
    ):
        # Taking the overlay down at the moment recording starts took the
        # frame with it, leaving nothing on screen saying what was live.
        # The report was exactly that: "i dragged to a region and now idk
        # where its recording".
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay", "save")

        assert controller.recording.chrome.region_frame.is_showing() is True

        controller.recording.stop()

        # Gone even though the bar stays: an outline round nothing until
        # the bar times out is worse than none at all.
        assert controller.recording.chrome.region_frame.is_showing() is False
        assert controller.recording.bar.widget is not None

    def test_a_full_screen_recording_says_how_to_stop_it(
        self, make_controller, monkeypatch, tmp_path
    ):
        # It films every monitor, so there is nowhere to put a bar that
        # would not be in the file -- which removes the only visible Stop.
        # The tray icon and the shell's own dot are enough to notice and
        # not enough to act on, so the shortcut is said out loud.
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([FakeRecordingBackend()]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        messages = []
        monkeypatch.setattr(controller.notices, "say", messages.append)

        _record(controller, None, "No delay", "save")

        assert any("stop" in m.lower() for m in messages), messages
        assert any(setup_desktop.load_shortcut() in m for m in messages), messages

    def test_a_region_recording_says_no_such_thing(
        self, make_controller, monkeypatch, tmp_path
    ):
        # A region has both an outline and a Stop button on screen, so the
        # same sentence there would be noise on every single recording.
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([FakeRecordingBackend()]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        messages = []
        monkeypatch.setattr(controller.notices, "say", messages.append)

        _record(controller, QRectF(0, 0, 100, 100), "No delay", "save")

        assert not any("whole screen" in m for m in messages), messages

    def test_a_full_screen_recording_gets_no_outline(
        self, make_controller, monkeypatch, tmp_path
    ):
        # The region is the screen, so a border round it would be useless
        # and, on the edges, in the recording.
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([FakeRecordingBackend()]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, None, "No delay", "save")

        assert controller.recording.chrome.region_frame.is_showing() is False

    def test_the_bar_stays_up_saying_what_was_produced(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _backend = self._stopped_recording(
            make_controller, monkeypatch, tmp_path
        )

        assert controller.recording.bar.widget is not None
        assert controller.recording.bar.widget.state() == RecordingBar.DONE
        summary = controller.recording.bar.widget._summary.text()
        # Duration, size and container -- the three things you would
        # otherwise open a file manager to find out.
        assert "00:00" in summary
        assert "2.1 MB" in summary
        assert "mp4" in summary or "webm" in summary

    def test_the_finished_bar_moves_to_the_monitors_top_centre(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _backend = self._stopped_recording(
            make_controller, monkeypatch, tmp_path
        )

        bar = controller.recording.bar.widget
        usable = usable_area_for(QRectF(0, 0, 800, 600))
        assert abs(bar.geometry().center().x() - usable.center().x()) <= 1
        assert bar.geometry().top() == round(usable.top() + 12)

    def test_the_next_snip_takes_the_finished_bar_down_first(
        self, make_controller, monkeypatch, tmp_path
    ):
        # Left up, the summary of the last recording is photographed into
        # the next snip's frozen frame and then sits on top of it too.
        controller, _backend = self._stopped_recording(
            make_controller, monkeypatch, tmp_path
        )
        landed = controller.recording.finished.landed
        assert controller.recording.bar.widget is not None
        seen = []
        capture = controller.snips._registry.capture

        def capturing():
            seen.append(controller.recording.bar.widget)
            return capture()

        monkeypatch.setattr(controller.snips._registry, "capture", capturing)

        controller.start_capture()

        assert seen == [None]
        assert controller.recording.finished._linger is None
        # Taken down, not discarded: the recording it described is kept.
        assert landed.exists()
        controller.overlay.window.close()

    def test_a_bar_that_has_not_moved_is_not_placed_again(
        self, make_controller, monkeypatch, tmp_path
    ):
        # Every tick of a recording repositions the bar. Where the
        # compositor does the placing that is processes started from the UI
        # thread, so it is only asked when the answer would differ.
        controller, _backend = self._stopped_recording(
            make_controller, monkeypatch, tmp_path
        )
        placed = []
        monkeypatch.setattr(platform.current, "places_windows", lambda: False)
        monkeypatch.setattr(
            platform.current,
            "place_recording_controls",
            lambda bar, top_left, size: placed.append((top_left, size)) or True,
        )

        controller.recording.bar.reposition()
        controller.recording.bar.reposition()
        assert len(placed) == 1

        controller.recording.bar.anchor = controller.recording.bar.anchor + QPointF(40, 0)
        controller.recording.bar.reposition()
        assert len(placed) == 2

    def test_open_uses_the_editor_as_the_only_finished_ui(
        self, make_controller, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([FakeRecordingBackend()]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        opened = []
        monkeypatch.setattr(controller.editors, "open_player", opened.append)
        _record(controller, QRectF(0, 0, 100, 100), "No delay", "open")
        _backend, path, _after = controller.recording.state.active
        Path(path).write_bytes(b"video")

        controller.recording.stop()

        assert len(opened) == 1
        assert opened[0].exists()
        assert controller.recording.bar.widget is None
        assert controller.recording.finished._linger is None
        assert controller.recording.finished.landed is None

    def test_discard_after_landing_removes_the_file_it_named(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, backend = self._stopped_recording(
            make_controller, monkeypatch, tmp_path
        )
        landed = controller.recording.finished.landed
        assert landed.exists()

        controller.recording.bar.widget.discardClicked.emit()

        assert not landed.exists()
        assert controller.recording.bar.widget is None
        # Nothing to stop by then, so Discard must not reach for the
        # backend a second time.
        assert backend.stop_calls == [True]

    def test_the_bar_goes_by_itself_if_nothing_is_pressed(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _backend = self._stopped_recording(
            make_controller, monkeypatch, tmp_path
        )
        landed = controller.recording.finished.landed
        assert controller.recording.finished._linger is not None

        controller.recording.finished._linger.timeout.emit()

        assert controller.recording.bar.widget is None
        # Left alone means kept: the timer is a dismissal, not a discard.
        assert landed.exists()

    def test_a_failed_stop_leaves_no_bar_claiming_success(
        self, make_controller, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend(stop_error=RuntimeError("no"))
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay", "save")

        controller.recording.stop()

        # Nothing landed, so there is nothing to summarise -- a bar reading
        # "0:00 - 0.0 MB - webm" over a recording that failed would be the
        # toast naming a file nobody wrote, one screen further on.
        assert controller.recording.bar.widget is None
        assert controller.recording.finished.landed is None


class TestAppControllerDiscardRecording:
    """SNX-124 (recording.md ticket 9): the tray's own 'Discard recording'
    action -- stop the backend and throw the temp file away, no move, no
    clipboard, a distinct tray message.
    """

    def _start_a_recording(self, make_controller, monkeypatch):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay")
        return controller, backend

    def test_discard_action_is_enabled_while_recording_and_disabled_after(
        self, make_controller, monkeypatch
    ):
        controller, _backend = self._start_a_recording(make_controller, monkeypatch)

        assert controller.menu.discard_action.isEnabled() is True

        controller.recording.stop()

        assert controller.menu.discard_action.isEnabled() is False

    def test_snip_reads_stop_recording_while_recording(self, make_controller, monkeypatch):
        controller, _backend = self._start_a_recording(make_controller, monkeypatch)

        assert controller.menu.snip_action.text() == "Stop recording"

        controller.recording.stop()

        assert controller.menu.snip_action.text() == "Snip"

    def test_discard_stops_the_backend_and_deletes_the_temp_file(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, backend = self._start_a_recording(make_controller, monkeypatch)
        _rect, temp_path = backend.start_calls[0]

        controller.recording.discard()

        assert backend.stop_calls == [True]
        assert not Path(temp_path).exists()
        # No move: the save folder this file's autouse fixture points at
        # must stay empty.
        assert list(tmp_path.iterdir()) == []

    def test_discard_performs_no_clipboard_action(self, make_controller, monkeypatch):
        controller, backend = self._start_a_recording(make_controller, monkeypatch)
        copied = []
        monkeypatch.setattr(output, "copy_file_to_clipboard", lambda path: copied.append(path))

        controller.recording.discard()

        assert copied == []

    def test_discard_reports_a_distinct_message_from_a_normal_stop(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._start_a_recording(make_controller, monkeypatch)
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )

        controller.recording.discard()

        assert len(calls) == 1
        assert "discard" in calls[0][1].lower()

    def test_discarding_with_nothing_recording_is_a_noop(self, make_controller):
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )

        controller.recording.discard()  # must not raise

        assert controller.recording.state.active is None

    def test_a_discard_that_cannot_delete_the_file_says_so(
        self, make_controller, monkeypatch
    ):
        # Windows refuses to delete a file its recorder still holds open.
        # That used to escape the tray's slot as a PermissionError, after
        # which the user had been told nothing at all.
        controller, backend = self._start_a_recording(make_controller, monkeypatch)
        _rect, temp_path = backend.start_calls[0]
        real_unlink = Path.unlink

        def unlink(path, missing_ok=False):
            if path == Path(temp_path):
                raise PermissionError("in use by another process")
            real_unlink(path, missing_ok=missing_ok)

        monkeypatch.setattr(Path, "unlink", unlink)
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )

        controller.recording.discard()  # must not raise

        assert len(calls) == 1
        assert "could not be removed" in calls[0][1]
        assert controller.recording.state.active is None
        assert controller.recording.state.stopping is False


class TestAppControllerRecordingTempFileCleanup:
    """SNX-124 (recording.md ticket 9): what a previous run left in the
    working folder is dealt with before anything else runs -- junk deleted,
    and a recording that never landed kept.
    """

    def _launch(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )

    def _recover(self, controller, monkeypatch):
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)
        controller.recover_leftover_takes()
        while controller.leftover_takes.recovery is not None:
            QApplication.processEvents()
        return said

    def test_a_recording_that_never_landed_is_kept_and_announced(
        self, make_controller, monkeypatch
    ):
        leftover = takes.recording_temp_dir() / "crashed-recording.mp4"
        leftover.write_bytes(b"the only copy")

        controller = self._launch(make_controller)
        assert leftover.exists(), "a launch deleted the only copy of a recording"
        said = self._recover(controller, monkeypatch)

        (recovered,) = takes.recovered_folder().iterdir()
        assert recovered.read_bytes() == b"the only copy"
        assert recovered.suffix == ".mp4"
        assert not leftover.exists()
        assert len(said) == 1 and str(recovered) in said[0]

    def test_junk_is_deleted(self, make_controller, monkeypatch):
        folder = takes.recording_temp_dir()
        (folder / "copied").mkdir()
        copied = folder / "copied" / "on-the-clipboard.mp4"
        copied.write_bytes(b"pasted yesterday")
        reserved = folder / "reserved.mp4"
        reserved.touch()
        discarded = folder / "discarded.mp4"
        discarded.write_bytes(b"not wanted")
        marker = folder / "discarded.mp4.discarded"
        marker.touch()
        listing = folder / "rec.webm.pieces.txt"
        listing.write_text("file 'x'")

        controller = self._launch(make_controller)

        for path in (copied, reserved, discarded, marker, listing):
            assert not path.exists(), path.name
        assert self._recover(controller, monkeypatch) == []

    def test_a_leftover_that_cannot_be_deleted_does_not_stop_the_launch(
        self, make_controller, monkeypatch
    ):
        (takes.recording_temp_dir() / "reserved.mp4").touch()

        def refuse(self, missing_ok=False):
            raise PermissionError("in use")

        with monkeypatch.context() as patch:
            patch.setattr(Path, "unlink", refuse)
            self._launch(make_controller)  # must not raise

    def test_a_working_folder_that_cannot_be_read_does_not_stop_the_launch(
        self, make_controller, monkeypatch
    ):
        def refuse():
            raise PermissionError("somebody else's")

        monkeypatch.setattr(takes, "recording_temp_dir", refuse)
        self._launch(make_controller)  # must not raise

    def test_a_take_that_cannot_be_recovered_is_left_for_the_next_launch(
        self, make_controller, monkeypatch
    ):
        leftover = takes.recording_temp_dir() / "crashed-recording.mp4"
        leftover.write_bytes(b"the only copy")
        monkeypatch.setattr(
            takes, "move_whole",
            lambda *a: (_ for _ in ()).throw(OSError("no space left")),
        )

        controller = self._launch(make_controller)
        assert self._recover(controller, monkeypatch) == []
        self._launch(make_controller)

        assert leftover.read_bytes() == b"the only copy"

    @pytest.mark.skipif(not hasattr(os, "getuid"), reason="POSIX ownership")
    def test_the_working_folder_is_this_users_alone(self, monkeypatch, tmp_path):
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))

        folder = _REAL_RECORDING_TEMP_DIR()

        assert folder.parent == tmp_path
        assert str(os.getuid()) in folder.name
        assert folder.stat().st_mode & 0o777 == 0o700

    @pytest.mark.skipif(not hasattr(os, "getuid"), reason="POSIX ownership")
    def test_a_folder_somebody_else_planted_is_not_used(self, monkeypatch, tmp_path):
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        (tmp_path / f"snipux-recording-{os.getuid()}").symlink_to(elsewhere)
        home = tmp_path / "home"
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        monkeypatch.setattr(Path, "home", lambda: home)

        folder = _REAL_RECORDING_TEMP_DIR()

        assert home in folder.parents

    def test_recovered_recordings_go_beside_the_users_videos(self):
        assert _REAL_RECOVERED_FOLDER().parent == setup_desktop.default_recording_folder()

    def test_recording_temp_files_are_created_under_the_dedicated_subdirectory(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
        )

        _record(controller, QRectF(0, 0, 100, 100), "No delay")

        _rect, path = backend.start_calls[0]
        assert Path(path).parent == takes.recording_temp_dir()


class TestATrayThatArrivesLate:
    """Started at login, Snipux is running before the panel that hosts
    tray icons. It asked once, got no, and stayed without an icon, a menu
    or a notification for the whole session."""

    def _controller(self, make_controller, monkeypatch, available):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: available[0])
        )
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )

    def test_the_icon_appears_once_there_is_somewhere_to_put_it(
        self, make_controller, monkeypatch, capsys
    ):
        available = [False]
        controller = self._controller(make_controller, monkeypatch, available)
        shown = []
        monkeypatch.setattr(controller.tray.qt, "show", lambda: shown.append(True))
        said = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: said.append(args)
        )

        controller.tray._look_for_the_tray()

        assert shown == []
        assert controller.tray._watch.isActive()

        available[0] = True
        controller.tray._look_for_the_tray()

        assert shown == [True]
        assert controller.tray.available is True
        assert not controller.tray._watch.isActive()
        capsys.readouterr()
        controller.notices.say("Copied to clipboard")
        assert [args[1] for args in said] == ["Copied to clipboard"]
        assert "Copied" not in capsys.readouterr().out

    def test_nothing_is_watched_when_the_tray_was_there_from_the_start(
        self, make_controller, monkeypatch
    ):
        controller = self._controller(make_controller, monkeypatch, [True])

        assert not hasattr(controller.tray, "_watch")


class TestARecorderThatDiesIsNoticed:
    """Nothing watched the recorder during a recording, so one that
    crashed left the bar counting until Stop was pressed."""

    def test_the_next_tick_stops_and_says_so(self, make_controller, monkeypatch):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend(stop_error=RuntimeError("stopped by itself"))
        alive = [True]
        backend.is_running = lambda: alive[0]
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        said = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: said.append(args)
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay")
        assert controller.recording.state.active is not None

        alive[0] = False
        controller.recording.live.tick()

        assert backend.stop_calls == [True]
        assert controller.recording.state.active is None
        assert any("stopped by itself" in call[1] for call in said)

    def test_a_paused_recording_says_so_on_the_tray(self, make_controller, monkeypatch):
        backend = FakeRecordingBackend(can_pause=True)
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay")

        controller.recording.live.toggle_pause()
        controller.recording.live.tick()

        assert controller.tray.qt.toolTip().startswith("Paused")
        assert controller.recording.bar.widget.is_paused()

        controller.recording.live.toggle_pause()
        controller.recording.live.tick()

        assert not controller.tray.qt.toolTip().startswith("Paused")
        assert not controller.recording.bar.widget.is_paused()


class TestAppControllerRecordingDiskSpace:
    """SNX-124 (recording.md ticket 9): running out of disk during a
    recording is reported, not failed silently -- piggybacked on the
    once-a-second elapsed-time tick via an injected `disk_usage` factory.
    """

    def _disk_usage_reporting(self, free_bytes):
        return lambda path: SimpleNamespace(free=free_bytes)

    def test_low_free_space_stops_the_recording_within_one_tick(
        self, make_controller, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
            disk_usage=self._disk_usage_reporting(1024),
        )
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )

        # `_start_recording_ui` fires the elapsed-time tick once immediately
        # (SNX-123 ticket 8, so a recording stopped inside the first second
        # still shows 0:00 somewhere) -- the low-disk check piggybacks on
        # that same tick, so low free space is caught on this very first
        # one, with no separate explicit tick needed.
        _record(controller, QRectF(0, 0, 100, 100), "No delay")

        assert backend.stop_calls == [True]
        assert controller.recording.state.active is None
        assert any("disk" in call[1].lower() for call in calls)

    def test_low_disk_stop_shows_one_toast_naming_where_it_landed(
        self, make_controller, monkeypatch, tmp_path
    ):
        # Review finding: `_check_recording_disk_space()` used to call
        # `_stop_recording()` (which itself toasts "Recording saved to
        # ..."), then show its own, separate low-disk message right after
        # -- two tray notifications for one event, with the first liable to
        # be clipped before it's read. There must be exactly one toast, and
        # it must still say where the file went.
        #
        # Explicitly after="save": "where it landed" is only a question for
        # the destination that lands anything, and the record side's
        # default is the clipboard.
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
            disk_usage=self._disk_usage_reporting(1024),
        )
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )

        _record(controller, QRectF(0, 0, 100, 100), "No delay", "save")

        assert len(calls) == 1
        # The actual recording, not config.json's own directory -- see the
        # note on test_stopping_moves_the_temp_file_into_the_save_folder.
        landed = next(p for p in tmp_path.iterdir() if p.is_file())
        assert str(landed) in calls[0][1]
        assert "disk" in calls[0][1].lower()

    def test_watches_the_temp_files_own_filesystem_not_the_save_folder(
        self, make_controller, monkeypatch, tmp_path
    ):
        # Review finding: the file actually growing during a recording
        # lives under `_recording_temp_dir()` (system temp), not the save
        # folder `_land_recording` only moves into once the recording is
        # done -- a tmpfs-mounted temp dir can fill up long before the save
        # folder's own free space would ever look low, so the check must
        # stat the former, not the latter.
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        queried = []

        def _disk_usage(path):
            queried.append(path)
            return SimpleNamespace(free=10 * 1024 * 1024 * 1024)

        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
            disk_usage=_disk_usage,
        )

        _record(controller, QRectF(0, 0, 100, 100), "No delay")

        _rect, path = backend.start_calls[0]
        assert queried == [str(Path(path).parent)]
        assert queried[0] != str(tmp_path)

    def test_plenty_of_free_space_does_not_touch_the_recording(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
            disk_usage=self._disk_usage_reporting(10 * 1024 * 1024 * 1024),
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay")

        controller.recording.live.tick()

        assert backend.stop_calls == []
        assert controller.recording.state.active is not None


class TestAppControllerOverlayDismissal:
    """SNX-62: `OverlayWindow.copy()`/`save()` used to flatten the image,
    toast, and return without ever dismissing the overlay -- so
    `start_capture()`'s re-entrancy guard (which read `self._overlay.
    isVisible()`) refused every later Snip request for the rest of the
    session, the instant a user pressed Copy or Save once. Drives the real
    floating-bar buttons through a real, controller-opened overlay -- not
    `overlay.copy()`/`overlay.save()` called directly, since the bug was
    specifically in what clicking the button did (or didn't) to the window,
    not in `copy()`/`save()`'s own flatten-and-emit behaviour, which
    test_overlay.py already covers.
    """

    def _start_capture_with_selection(self, make_controller):
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        controller.start_capture()
        overlay = controller.overlay.window
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(0, 0, 200, 200))
        return controller, overlay

    def test_copy_dismisses_the_overlay_and_a_later_snip_is_not_refused(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(output, "copy_image_to_clipboard", lambda image: None)
        controller, first_overlay = self._start_capture_with_selection(make_controller)

        # The overlay's bar leads with a split action now, not a pair of
        # icon buttons; its face fires whichever destination it shows.
        first_overlay._bar._action.activated.emit("Copy")

        # The bug: this used to still be `first_overlay`, still isVisible(),
        # forever -- so the request below was silently swallowed.
        assert controller.overlay.window is None

        controller.start_capture()

        assert controller.overlay.window is not None
        assert controller.overlay.window is not first_overlay

    def test_save_dismisses_the_overlay_and_a_later_snip_is_not_refused(
        self, make_controller, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        controller, first_overlay = self._start_capture_with_selection(make_controller)

        first_overlay._bar._action.activated.emit("Save")

        assert controller.overlay.window is None

        controller.start_capture()

        assert controller.overlay.window is not None
        assert controller.overlay.window is not first_overlay


class TestAppControllerTrayMenu:
    def test_tray_menu_offers_snip_settings_and_quit(self, make_controller):
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        # The old per-mode items are gone: OverlayWindow's own
        # capture-mode popover is what picks Region/Window/Full screen/
        # Browser once the overlay is open, per the ticket.
        assert controller.menu.snip_action.text() == "Snip"
        assert controller.menu.quit_action.text() == "Quit"
        # Settings sits between them: it is the second thing anyone opens a
        # tray menu for, and it must not be below Quit. Discard recording
        # (recording.md ticket 9) sits after it, disabled until a
        # recording is actually active -- see TestAppControllerDiscard.
        # "Check for updates" sits directly above Quit: it is the least
        # frequent thing in this menu and the only one that is not about
        # the snip in front of you, so it belongs at the bottom -- but
        # above Quit, which stays last. The editor sits under Snip,
        # set off from Settings and below by a separator (the "" row).
        assert [action.text() for action in controller.tray.qt.contextMenu().actions()] == [
            "Snip",
            "Show history",
            "Open editor",
            "",
            "Settings...",
            "Discard recording",
            "Check for updates",
            "Report a problem...",
            "Quit",
        ]

    def test_report_a_problem_opens_a_prefilled_issue(self, make_controller, monkeypatch):
        opened = []
        monkeypatch.setattr(
            report.QDesktopServices, "openUrl",
            lambda url: not opened.append(bytes(url.toEncoded()).decode()),
        )
        monkeypatch.setattr(report, "environment", lambda: "ENVIRONMENT")
        # A controller built with no tray has already noted that in
        # snipux.log, so there is a log to be asked about.
        monkeypatch.setattr(report, "ask_to_include_log", lambda: False)
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        controller.menu.report_action.trigger()

        assert opened == [report.issue_url("ENVIRONMENT")]

    def test_settings_report_a_problem_opens_the_same_issue(self, make_controller, monkeypatch):
        opened = []
        monkeypatch.setattr(
            report.QDesktopServices, "openUrl",
            lambda url: not opened.append(bytes(url.toEncoded()).decode()),
        )
        monkeypatch.setattr(report, "environment", lambda: "ENVIRONMENT")
        # A controller built with no tray has already noted that in
        # snipux.log, so there is a log to be asked about.
        monkeypatch.setattr(report, "ask_to_include_log", lambda: False)
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )
        controller.open_settings()

        try:
            controller.settings.dialog.report_button.click()
        finally:
            controller.settings.dialog.close()

        assert opened == [report.issue_url("ENVIRONMENT")]

    def test_discard_action_starts_disabled(self, make_controller):
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        assert controller.menu.discard_action.isEnabled() is False

    def test_snip_action_starts_a_capture(self, make_controller):
        # Asserts on the real effect of triggering the action, not on
        # whether start_capture() was called via a monkeypatched instance
        # attribute: the action's `triggered` signal is connected at
        # __init__ time, so replacing `controller.start_capture` afterwards
        # would never be seen by an already-connected slot.
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )

        controller.menu.snip_action.trigger()

        assert isinstance(controller.overlay.window, OverlayWindow)

    def test_quit_action_does_not_raise_with_no_running_event_loop(self, make_controller):
        # No test in this file ever calls .exec(), so QApplication.quit()
        # here is a harmless no-op rather than a process exit — this needs
        # no mocking to keep pytest alive, per PLAN.md.
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        controller.menu.quit_action.trigger()


class TestAppControllerCopyHistory:
    """The tray's Copy history: the last few copies, a click copying one
    again. The list itself is output.py's and tested in test_output.py."""

    @pytest.fixture(autouse=True)
    def _no_wl_copy(self, monkeypatch):
        monkeypatch.setattr(output.shutil, "which", lambda name: None)

    def _make(self, make_controller):
        return make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

    def _rows(self, controller):
        return [
            action for action in controller.copies_menu.qt.actions()
            if not action.isSeparator()
        ]

    def test_hidden_until_something_is_copied(self, make_controller):
        controller = self._make(make_controller)

        assert controller.copies_menu.qt.menuAction() not in controller.menu.qt.actions()

    def test_a_copy_anywhere_shows_up_without_the_menu_asking(self, make_controller):
        controller = self._make(make_controller)

        output.copy_text_to_clipboard("some recognised text")
        output.copy_image_to_clipboard(make_image())

        texts = [action.text() for action in self._rows(controller)]
        assert texts[0].startswith("Picture ")
        assert "some recognised text" in texts[1]
        assert texts[2] == "Clear history"
        assert controller.copies_menu.qt.menuAction() in controller.menu.qt.actions()

    def test_it_sits_below_recent_and_above_the_editors(self, make_controller, tmp_path):
        controller = self._make(make_controller)
        path = tmp_path / "snip.png"
        path.write_bytes(b"x")
        output.copy_text_to_clipboard("copied")
        controller.captured.on_captured(make_image(), path)

        actions = controller.menu.qt.actions()
        recent = actions.index(controller.saves_menu.qt.menuAction())
        history = actions.index(controller.copies_menu.qt.menuAction())
        assert recent + 1 == history
        assert actions[history + 1] is controller.menu.editor_action

    def test_long_text_is_cut_short_in_its_row(self, make_controller):
        controller = self._make(make_controller)

        output.copy_text_to_clipboard("word " * 50)

        assert "…" in self._rows(controller)[0].text()

    def test_clicking_a_row_copies_it_again(self, make_controller, qapp):
        controller = self._make(make_controller)
        output.copy_text_to_clipboard("the one I wanted")
        output.copy_text_to_clipboard("something later")

        self._rows(controller)[1].trigger()

        assert qapp.clipboard().text() == "the one I wanted"
        assert "the one I wanted" in self._rows(controller)[0].text()

    def test_clear_history_empties_and_hides_it(self, make_controller):
        controller = self._make(make_controller)
        output.copy_text_to_clipboard("gone")

        self._rows(controller)[-1].trigger()

        assert output.copy_history() == []
        assert controller.copies_menu.qt.menuAction() not in controller.menu.qt.actions()


class TestAppControllerHistoryPanel:
    """Double-click (or Show history): the panel of recent copies and
    saves. The panel itself is tested in test_history.py."""

    @pytest.fixture(autouse=True)
    def _no_wl_copy(self, monkeypatch):
        monkeypatch.setattr(output.shutil, "which", lambda name: None)

    def _make(self, make_controller):
        return make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

    def _saved(self, tmp_path, name="snip.png"):
        path = tmp_path / name
        image = QImage(40, 30, QImage.Format.Format_RGB32)
        image.fill(0xFF00FF00)
        image.save(str(path), "PNG")
        return path

    def test_show_history_opens_one_panel_with_both_lists(self, make_controller, tmp_path):
        controller = self._make(make_controller)
        output.copy_text_to_clipboard("copied text")
        controller.captured.on_captured(make_image(), self._saved(tmp_path))

        controller.menu.history_action.trigger()
        first = controller.history.panel
        controller.menu.history_action.trigger()

        assert controller.history.panel is first
        assert len(first.cards) == 1
        first.show_tab("Saved")
        assert len(first.cards) == 1
        first.close()

    def test_a_copy_while_it_is_open_shows_up_in_it(self, make_controller):
        controller = self._make(make_controller)
        controller.open_history()

        output.copy_text_to_clipboard("arrived later")

        assert controller.history.panel.cards[0].preview.text() == "arrived later"
        controller.history.panel.close()

    def test_clicking_a_saved_image_copies_its_picture(self, make_controller, qapp, tmp_path):
        controller = self._make(make_controller)
        path = self._saved(tmp_path)
        controller.open_history()

        controller.history.panel.copy_requested.emit(path)

        assert qapp.clipboard().image().pixel(0, 0) == 0xFF00FF00
        assert controller.history.panel is None or not controller.history.panel.isVisible()

    def test_clicking_a_saved_recording_copies_the_file(self, make_controller, monkeypatch, tmp_path):
        controller = self._make(make_controller)
        path = tmp_path / "clip.mp4"
        path.write_bytes(b"x")
        copied = []
        monkeypatch.setattr(output, "copy_file_to_clipboard", copied.append)
        controller.open_history()

        controller.history.panel.copy_requested.emit(path)

        assert copied == [path]

    def test_clicking_a_copy_puts_it_back(self, make_controller, qapp):
        controller = self._make(make_controller)
        output.copy_text_to_clipboard("wanted")
        output.copy_text_to_clipboard("later")
        controller.open_history()

        controller.history.panel.copy_requested.emit(output.copy_history()[1])

        assert qapp.clipboard().text() == "wanted"

    def test_a_real_click_survives_the_list_being_rebuilt_under_it(
        self, make_controller, qapp, monkeypatch
    ):
        # The copy rebuilds the panel while the clicked card is still in its
        # own mouse handler; PyQt reports an exception there through here.
        raised = []
        monkeypatch.setattr(sys, "excepthook", lambda *exc: raised.append(exc))
        controller = self._make(make_controller)
        output.copy_text_to_clipboard("wanted")
        output.copy_text_to_clipboard("later")
        controller.open_history()
        card = controller.history.panel.cards[1]

        QTest.mouseClick(card, Qt.MouseButton.LeftButton, pos=QPoint(10, 10))
        qapp.processEvents()

        assert qapp.clipboard().text() == "wanted"
        assert raised == []

    def test_a_copied_recording_that_is_gone_is_not_listed(
        self, make_controller, tmp_path
    ):
        controller = self._make(make_controller)
        output.copy_text_to_clipboard("still here")
        path = tmp_path / "clip.mp4"
        path.write_bytes(b"x")
        output.copy_file_to_clipboard(path)
        controller.open_history()
        assert len(controller.history.panel.cards) == 2

        path.unlink()
        controller.history.panel.copy_requested.emit(output.copy_history()[0])

        assert len(controller.history.panel.cards) == 1

    def test_a_copied_recording_that_is_gone_says_so(self, make_controller, monkeypatch, tmp_path):
        controller = self._make(make_controller)
        path = tmp_path / "clip.mp4"
        path.write_bytes(b"x")
        output.copy_file_to_clipboard(path)
        path.unlink()
        said, recopied = [], []
        monkeypatch.setattr(controller.notices, "say", said.append)
        monkeypatch.setattr(output, "recopy", recopied.append)
        controller.open_history()

        controller.history.panel.copy_requested.emit(output.copy_history()[0])
        controller.copies_menu.qt.actions()[0].trigger()
        controller.history.panel.close()

        assert recopied == []
        assert len(said) == 2 and all("clip.mp4 is gone" in message for message in said)

    def test_open_goes_to_the_default_app(self, make_controller, monkeypatch, tmp_path):
        controller = self._make(make_controller)
        path = self._saved(tmp_path)
        opened = []
        monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url))
        controller.open_history()

        controller.history.panel.open_requested.emit(path)

        assert [Path(url.toLocalFile()) for url in opened] == [path]


class TestReportingWithNoTray:
    """Stock GNOME shows no tray icon, so nothing hung off one is seen."""

    def _make(self, make_controller, monkeypatch, *, tray, notifies=True):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: tray)
        )
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )
        shown, sent, noted = [], [], []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args: shown.append(args[:2])
        )
        monkeypatch.setattr(
            platform.current,
            "notify",
            lambda title, message: sent.append((title, message)) or notifies,
        )
        monkeypatch.setattr(log, "note", lambda line, **kwargs: noted.append(line))
        return controller, shown, sent, noted

    def test_a_failed_snip_is_a_desktop_notification_and_is_logged(
        self, make_controller, monkeypatch
    ):
        controller, shown, sent, noted = self._make(make_controller, monkeypatch, tray=False)

        controller.start_capture()

        assert shown == []
        assert [title for title, _message in sent] == ["Snip failed"]
        assert noted[-1].startswith("Snip failed: ")

    @pytest.mark.parametrize("say", ["say", "warn"])
    def test_every_other_report_goes_the_same_way(self, make_controller, monkeypatch, say):
        controller, _shown, sent, _noted = self._make(make_controller, monkeypatch, tray=False)

        getattr(controller.notices, say)("something happened")

        assert sent == [("Snipux", "something happened")]

    def test_with_nowhere_to_show_it_it_is_logged(self, make_controller, monkeypatch):
        controller, _shown, _sent, noted = self._make(
            make_controller, monkeypatch, tray=False, notifies=False
        )

        controller.notices.say("something happened")

        assert noted[-1] == "something happened"

    def test_a_tray_icon_keeps_its_own_balloon(self, make_controller, monkeypatch):
        controller, shown, sent, _noted = self._make(make_controller, monkeypatch, tray=True)

        controller.notices.warn("something happened")

        assert shown == [("Snipux", "something happened")]
        assert sent == []


class TestTheTrayToggles:
    def _make(self, make_controller, monkeypatch, *, host=True, **toggles):
        setup_desktop.save_tray_toggles(toggles)
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: host)
        )
        return make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

    def test_the_icon_is_not_shown_when_turned_off(self, make_controller, monkeypatch):
        controller = self._make(make_controller, monkeypatch, tray=False)

        assert not controller.tray.qt.isVisible()

    def test_a_tray_that_turns_up_later_does_not_show_it_either(
        self, make_controller, monkeypatch
    ):
        controller = self._make(make_controller, monkeypatch, host=False, tray=False)
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )

        controller.tray._look_for_the_tray()

        assert not controller.tray.qt.isVisible()

    def test_saving_settings_applies_it_at_once(self, make_controller, monkeypatch):
        controller = self._make(make_controller, monkeypatch)
        controller.shortcut.bound = setup_desktop.load_shortcut()
        assert controller.tray.qt.isVisible()

        setup_desktop.save_tray_toggles({"tray": False})
        controller._on_settings_saved()
        assert not controller.tray.qt.isVisible()

        setup_desktop.save_tray_toggles({"tray": True})
        controller._on_settings_saved()
        assert controller.tray.qt.isVisible()

    def test_a_hidden_icon_shows_no_balloon_where_the_desktop_notifies(
        self, make_controller, monkeypatch
    ):
        controller = self._make(make_controller, monkeypatch, tray=False)
        sent = []
        monkeypatch.setattr(
            platform.current, "notify", lambda *args: sent.append(args) or True
        )

        controller.notices.warn("something happened")

        assert sent == [("Snipux", "something happened")]
        assert not controller.tray.qt.isVisible()

    def test_where_it_does_not_the_icon_is_up_for_the_balloon_only(
        self, make_controller, monkeypatch
    ):
        controller = self._make(make_controller, monkeypatch, tray=False)
        shown = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args: shown.append(args)
        )

        controller.notices.warn("something happened")
        assert shown and controller.tray.qt.isVisible()

        controller.tray._balloon_timer.timeout.emit()
        assert not controller.tray.qt.isVisible()

    def test_recent_saves_can_be_left_out_of_the_menu(
        self, make_controller, monkeypatch, tmp_path
    ):
        path = tmp_path / "snip.png"
        path.write_bytes(b"x")
        setup_desktop.add_recent_capture(path)
        controller = self._make(make_controller, monkeypatch, recent=False)
        rows = lambda: [action.text() for action in controller.menu.qt.actions()]  # noqa: E731
        assert "Recent saves" not in rows()
        # Out of the menu, not forgotten.
        assert setup_desktop.load_recent_captures() == [path]

        setup_desktop.save_tray_toggles({"recent": True})
        controller.shortcut.bound = setup_desktop.load_shortcut()
        controller._on_settings_saved()
        assert "Recent saves" in rows()


class TestAppControllerTrayEditor:
    """Open editor: the window a fresh snip or recording opens in, with
    nothing needing to be taken first."""

    def _make(self, make_controller):
        return make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

    def test_it_opens_the_editor_window(self, make_controller):
        controller = self._make(make_controller)

        controller.menu.editor_action.trigger()

        assert controller.editors.window.isVisible()
        assert controller.editors.window.pages == []

    def test_a_second_click_raises_the_one_already_open(self, make_controller):
        controller = self._make(make_controller)
        controller.menu.editor_action.trigger()
        first = controller.editors.window

        controller.menu.editor_action.trigger()

        assert controller.editors.window is first


class TestAppControllerRecentCaptures:
    """#85: a tray Recent section listing the last few captures, newest
    first, each row opening the file it names.
    """

    def _make(self, make_controller):
        return make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

    def _recent_texts(self, controller):
        return [action.text() for action in controller.saves_menu.qt.actions()]

    def _start_a_recording(self, make_controller, monkeypatch, after="save"):
        # Duplicated from TestAppControllerLandingRecording's own helper,
        # the same way that class's helper is itself already duplicated
        # from TestAppControllerRecordingHud's -- each class here keeps its
        # own copy rather than sharing one across files.
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay", after)
        return controller, backend

    def test_nothing_appears_in_the_tray_menu_with_an_empty_list(self, make_controller):
        controller = self._make(make_controller)

        assert controller.saves_menu.qt.menuAction() not in controller.menu.qt.actions()
        assert self._recent_texts(controller) == []

    def test_a_still_with_a_file_is_added_newest_first(self, make_controller, tmp_path):
        controller = self._make(make_controller)
        first = tmp_path / "Screenshot from 2026-09-16 10-00-00.png"
        first.write_bytes(b"one")
        second = tmp_path / "Screenshot from 2026-09-16 10-05-00.png"
        second.write_bytes(b"two")

        controller.captured.on_captured(make_image(), first)
        controller.captured.on_captured(make_image(), second)

        assert self._recent_texts(controller) == [second.name, first.name]
        assert controller.saves_menu.qt.menuAction() in controller.menu.qt.actions()

    def test_starting_up_lists_recent_saves_without_decoding_them(
        self, make_controller, tmp_path, monkeypatch
    ):
        # Every recent save was decoded full-size before the tray icon was
        # even shown.
        saved = tmp_path / "Screenshot from 2026-09-16 10-00-00.png"
        make_image().save(str(saved), "PNG")
        setup_desktop.save_recent_captures([saved])
        decoded = []
        monkeypatch.setattr(
            history, "saved_thumbnail", lambda path: decoded.append(path)
        )

        controller = self._make(make_controller)

        assert self._recent_texts(controller) == [saved.name]
        assert decoded == []

    def test_opening_the_menu_gives_the_rows_their_pictures(
        self, make_controller, tmp_path
    ):
        saved = tmp_path / "Screenshot from 2026-09-16 10-00-00.png"
        make_image().save(str(saved), "PNG")
        setup_desktop.save_recent_captures([saved])
        controller = self._make(make_controller)

        controller.menu.qt.aboutToShow.emit()

        assert not controller.saves_menu.qt.actions()[0].icon().isNull()

    def test_a_snip_just_saved_is_not_decoded_again_for_its_row(
        self, make_controller, tmp_path, monkeypatch
    ):
        controller = self._make(make_controller)
        saved = tmp_path / "Screenshot from 2026-09-16 10-00-00.png"
        image = make_image()
        image.save(str(saved), "PNG")

        def never(*_args):
            raise AssertionError("the saved file was read back")

        monkeypatch.setattr(history, "QImageReader", never)
        controller.captured.on_captured(image, saved)

        assert not controller.saves_menu.qt.actions()[0].icon().isNull()

    def test_a_clipboard_only_still_adds_nothing(self, make_controller):
        controller = self._make(make_controller)

        controller.captured.on_captured(make_image(), None)

        assert self._recent_texts(controller) == []
        assert controller.saves_menu.qt.menuAction() not in controller.menu.qt.actions()

    def test_a_row_names_the_filename_not_the_full_path(self, make_controller, tmp_path):
        controller = self._make(make_controller)
        nested = tmp_path / "deeply" / "nested" / "folder"
        nested.mkdir(parents=True)
        path = nested / "snip.png"
        path.write_bytes(b"x")

        controller.captured.on_captured(make_image(), path)

        assert self._recent_texts(controller) == ["snip.png"]

    def test_capped_at_the_max(self, make_controller, tmp_path):
        controller = self._make(make_controller)
        paths = []
        for index in range(setup_desktop.RECENT_CAPTURES_MAX + 2):
            path = tmp_path / f"snip-{index}.png"
            path.write_bytes(b"x")
            paths.append(path)
            controller.captured.on_captured(make_image(), path)

        newest_first = list(reversed(paths[-setup_desktop.RECENT_CAPTURES_MAX :]))
        assert self._recent_texts(controller) == [p.name for p in newest_first]

    def test_clicking_a_row_opens_it_with_the_system_default_app(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller = self._make(make_controller)
        path = tmp_path / "snip.png"
        path.write_bytes(b"x")
        controller.captured.on_captured(make_image(), path)
        opened = []
        monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url))

        controller.saves_menu.qt.actions()[0].trigger()

        assert len(opened) == 1
        # As paths, not strings: Qt spells a Windows path with forward
        # slashes, and `str(path)` with backslashes.
        assert Path(opened[0].toLocalFile()) == path

    def test_a_row_whose_file_is_missing_is_dropped_when_the_menu_rebuilds(
        self, make_controller, tmp_path
    ):
        controller = self._make(make_controller)
        path = tmp_path / "snip.png"
        path.write_bytes(b"x")
        controller.captured.on_captured(make_image(), path)
        path.unlink()

        # aboutToShow, not another capture landing -- see the ticket's own
        # Context note on why the rebuild can't rely on this signal alone,
        # covered separately by the "capture lands" tests above.
        controller.menu.qt.aboutToShow.emit()

        assert self._recent_texts(controller) == []
        assert controller.saves_menu.qt.menuAction() not in controller.menu.qt.actions()
        assert setup_desktop.load_recent_captures() == []

    def test_clicking_a_row_whose_file_vanished_since_the_last_rebuild_removes_it_with_a_toast(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller = self._make(make_controller)
        path = tmp_path / "snip.png"
        path.write_bytes(b"x")
        controller.captured.on_captured(make_image(), path)
        action = controller.saves_menu.qt.actions()[0]
        path.unlink()  # vanished after the rebuild, before the click
        opened = []
        monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url))
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)

        action.trigger()

        assert opened == []
        assert len(said) == 1
        assert path.name in said[0]
        assert setup_desktop.load_recent_captures() == []
        assert self._recent_texts(controller) == []

    def test_a_recording_saved_to_a_folder_is_added(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _backend = self._start_a_recording(make_controller, monkeypatch, after="save")

        controller.recording.stop()

        # The actual recording, not config.json's own directory (the Recent
        # list this test is exercising lives there too).
        landed = next(p for p in tmp_path.iterdir() if p.is_file())
        assert self._recent_texts(controller) == [landed.name]

    def test_a_recording_opened_in_the_player_is_added(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _backend = self._start_a_recording(make_controller, monkeypatch, after="open")
        # Never the real player: it would load the fake recording's bytes into
        # a media backend, which on Windows takes the test process down.
        opened = []
        monkeypatch.setattr(controller.editors, "open_player", opened.append)

        controller.recording.stop()

        landed = next(p for p in tmp_path.iterdir() if p.is_file())
        assert opened == [landed]
        assert self._recent_texts(controller) == [landed.name]

    def test_a_recording_copied_to_the_clipboard_adds_nothing(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _backend = self._start_a_recording(
            make_controller, monkeypatch, after="instant"
        )
        monkeypatch.setattr(output, "copy_file_to_clipboard", lambda path: None, lambda editor: None)

        controller.recording.stop()

        assert self._recent_texts(controller) == []
        assert list(tmp_path.iterdir()) == []

    def test_the_list_survives_a_restart(self, make_controller, tmp_path):
        controller = self._make(make_controller)
        path = tmp_path / "snip.png"
        path.write_bytes(b"x")
        controller.captured.on_captured(make_image(), path)

        fresh = self._make(make_controller)

        assert self._recent_texts(fresh) == [path.name]


class TestAppControllerIcon:
    """SNX-81: the tray icon and the application's window icon are both
    the vendored `design/logo/` artwork now, not a drawn placeholder.
    """

    def test_tray_icon_is_the_vendored_artwork_not_a_drawn_placeholder(
        self, make_controller
    ):
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        # The old placeholder was a single 32x32 solid-colour QPixmap --
        # more than one available size only happens once real multi-size
        # artwork has been loaded.
        assert len(controller.tray.qt.icon().availableSizes()) > 1

    def test_sets_the_applications_window_icon_from_the_same_artwork(
        self, make_controller
    ):
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        window_icon = QApplication.instance().windowIcon()
        assert not window_icon.isNull()
        assert window_icon.cacheKey() == controller.tray.qt.icon().cacheKey()

    def test_tray_still_starts_when_the_artwork_cannot_be_loaded(
        self, make_controller, monkeypatch, tmp_path
    ):
        # AC: a broken/missing icon must not stop the tray -- and the whole
        # resident process -- from starting.
        monkeypatch.setattr(artwork, "_LOGO_DIR", tmp_path / "no-such-dir")

        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        assert not controller.tray.qt.icon().isNull()
        assert controller.menu.snip_action.text() == "Snip"


class TestNoSystemTray:
    """SNX-54: `QSystemTrayIcon.isSystemTrayAvailable()` is what decides
    whether the tray icon is actually shown -- exercised here by faking
    both outcomes directly (per the ticket's own acceptance criterion),
    rather than depending on whatever the machine running the suite
    happens to report. That matters in practice too: under the offscreen
    platform this whole file runs under, it reports False, which is why
    the tray-reporting tests above force it True instead of relying on the
    ambient value.
    """

    def test_tray_icon_is_shown_when_a_tray_is_available(self, make_controller, monkeypatch):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )

        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        assert controller.tray.qt.isVisible() is True

    def test_tray_icon_is_not_shown_when_no_tray_is_available(self, make_controller, monkeypatch):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False)
        )

        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        assert controller.tray.qt.isVisible() is False

    def test_prints_once_on_stdout_when_no_tray_is_available(
        self, make_controller, monkeypatch, capsys
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False)
        )

        make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        out = capsys.readouterr().out
        assert out.count("No system tray") == 1
        # Must actually say how to quit, not just that there's no icon --
        # with the tray's own Quit menu item invisible, this is the only
        # place that answer is ever given to the user.
        assert "quit" in out.lower()

    def test_says_nothing_when_a_tray_is_available(self, make_controller, monkeypatch, capsys):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )

        make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        out = capsys.readouterr().out
        assert "No system tray" not in out

    def test_app_still_responds_to_a_snip_request_with_no_tray_available(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False)
        )
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )

        controller.start_capture()

        assert isinstance(controller.overlay.window, OverlayWindow)

    def test_capture_failure_is_still_reported_on_stdout_with_no_tray_available(
        self, make_controller, monkeypatch, capsys
    ):
        # AC: "a capture failure is still reported to the user when there
        # is no tray to show a balloon message in" -- showMessage() has
        # nowhere to appear on an icon that was never shown, so this must
        # not silently swallow the failure instead.
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False)
        )
        registry = BackendRegistry([FailingCaptureBackend()])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        capsys.readouterr()  # discard the "no tray available" notice from __init__
        show_message_calls = []
        monkeypatch.setattr(
            controller.tray.qt,
            "showMessage",
            lambda *args, **kwargs: show_message_calls.append(args),
        )

        controller.start_capture()

        out = capsys.readouterr().out
        assert "failing" in out
        assert "capture failed" in out
        assert show_message_calls == []


class TestRunResidentApp:
    """Exercises `run_resident_app()` itself, not just the two pieces it
    wires together — per REVIEW.md, `AppController`/`Transport` being
    individually tested above doesn't cover run_resident_app's own
    branching (try_claim() -> forward-and-return, vs. construct
    AppController and run the event loop). A flipped `not`, or an
    AppController built unconditionally, would pass every other test in
    this file.

    `QApplication.exec` is monkeypatched rather than genuinely entered:
    this file's `qapp` fixture shares one real QApplication across the
    whole module, so actually blocking in `.exec()` here would hang
    every test that runs after this one instead of failing this one.
    """

    def test_forwards_request_without_starting_a_second_instance(self, monkeypatch):
        # Proves the forwarding branch never reaches app.exec(): if it did
        # -- e.g. the try_claim() check inverted, or AppController built
        # regardless of the result -- this raises instead of silently
        # passing.
        def _must_not_be_called(self):
            raise AssertionError("app.exec() must not run when forwarding to an existing instance")

        monkeypatch.setattr(QApplication, "exec", _must_not_be_called)

        state = make_transport_state()
        state["claimed"] = True  # simulates a resident instance already running
        transport = FakeTransport(state)

        result = run_resident_app(registry=BackendRegistry(), transport=transport)

        assert result == 0
        assert state["forwarded_requests"] == 1
        # Nothing ever registered a listener: no AppController was built.
        assert state["primary_on_request"] is None

    def test_becomes_primary_and_runs_the_event_loop(self, monkeypatch):
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)

        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)

        state = make_transport_state()
        transport = FakeTransport(state)

        try:
            result = run_resident_app(registry=BackendRegistry(), transport=transport)

            assert result == 0
            assert len(created) == 1
            # transport.listen() only happens inside AppController.__init__,
            # so this confirms the primary path actually constructed one
            # rather than just returning app.exec()'s value by coincidence.
            assert state["primary_on_request"] is not None
        finally:
            created[0].tray.qt.hide()

    def test_running_resident_for_the_first_time_runs_first_launch_setup(self, monkeypatch):
        # AC: "the first launch installs the desktop integration and binds
        # the shortcut without the user running --setup" -- proving
        # _become_resident() actually reaches run_first_launch_setup(), the
        # same way it already proves install_hotkey_listener() is reached
        # for the process that really becomes resident.
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)

        calls = []
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

            def run_first_launch_setup(self):
                calls.append(True)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)

        state = make_transport_state()
        transport = FakeTransport(state)

        try:
            result = run_resident_app(registry=BackendRegistry(), transport=transport)

            assert result == 0
            assert calls == [True]
        finally:
            created[0].tray.qt.hide()

    def test_running_resident_calls_ensure_stable_install(self, monkeypatch):
        # SNX-103: proves _become_resident() reaches
        # platform.current.ensure_stable_install() -- unlike
        # run_first_launch_setup() just above, this has to run on *every*
        # launch that becomes resident, not just the first, so a newer
        # portable download run over an already-set-up older install
        # still relocates itself rather than the record above staying
        # silent forever after the first launch.
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)

        calls = []
        monkeypatch.setattr(
            platform.current, "ensure_stable_install", lambda: calls.append(True) or None
        )

        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)

        state = make_transport_state()
        transport = FakeTransport(state)

        try:
            result = run_resident_app(registry=BackendRegistry(), transport=transport)

            assert result == 0
            assert calls == [True]
        finally:
            created[0].tray.qt.hide()


class TestShortcutFlag:
    """`--shortcut` modifies `--setup` rather than being an action itself."""

    def test_is_passed_through_to_install_desktop_integration(self, monkeypatch):
        seen = {}
        monkeypatch.setattr(
            platform.current,
            "install_desktop_integration",
            lambda **kwargs: seen.update(kwargs) or 0,
        )

        assert main(["--setup", "--shortcut", "<Super><Shift>x"]) == 0
        assert seen["shortcut"] == "<Super><Shift>x"

    def test_setup_alone_passes_none_so_the_stored_value_wins(self, monkeypatch):
        seen = {}
        monkeypatch.setattr(
            platform.current,
            "install_desktop_integration",
            lambda **kwargs: seen.update(kwargs) or 0,
        )

        main(["--setup"])

        assert seen["shortcut"] is None

    def test_is_rejected_without_setup(self, capsys):
        with pytest.raises(SystemExit):
            main(["--shortcut", "<Super><Shift>x"])

        assert "only means anything alongside --setup" in capsys.readouterr().err


class TestTheQuitTimeUnbindDoesNotOutliveItsTest:
    """`install_hotkey_listener()` leaves `unbind_shortcut` connected to the
    one `QApplication` every test shares. conftest takes it off again after
    each test; without that, the next test to quit the application ran the
    real unbind -- which on a Hyprland desk rewrote the developer's own
    bindings.
    """

    def test_a_later_quit_does_not_run_it(self, make_controller, monkeypatch):
        ran = []
        monkeypatch.setattr(
            type(platform.current), "unbind_shortcut",
            lambda self: ran.append(1) or "", raising=False,
        )
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: True))
        monkeypatch.setattr(QApplication, "installNativeEventFilter", lambda self, f: None)
        monkeypatch.setattr(platform.current, "bind_shortcut", lambda shortcut=None: "")
        monkeypatch.setattr(
            platform.current, "registered_shortcut", "Control+Alt+S", raising=False
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))
        controller.install_hotkey_listener()

        QApplication.instance().aboutToQuit.emit()
        assert ran == [1], "the listener connects it; that is what must be undone"

        disconnect_quit_time_unbind()   # what conftest does after every test
        QApplication.instance().aboutToQuit.emit()

        assert ran == [1]


class TestWindowsHotkeyIntegration:
    """SNX-91: the resident app registers a global hotkey on Windows and
    starts a capture when it fires, even while another application has
    focus, and Settings' Save button re-registers it without a restart.

    Exercised through `AppController.install_hotkey_listener()` (what
    `app.py`'s `_become_resident()` calls once the process is actually
    resident, not `AppController.__init__` -- see that method's own
    docstring) with `platform.current`'s real `RegisterHotKey` calls
    mocked out, the same way `TestWindowsPlatform` (test_platform.py) keeps
    the suite from grabbing a real system-wide hotkey on whatever machine
    runs it. `HotkeyEventFilter.is_available()` is forced rather than relied
    on, so this coverage holds regardless of which OS actually runs pytest.
    """

    def test_is_a_no_op_when_unavailable(self, make_controller, monkeypatch):
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: False))
        install_calls = []
        monkeypatch.setattr(
            QApplication, "installNativeEventFilter", lambda self, f: install_calls.append(f)
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.install_hotkey_listener()

        assert controller.shortcut.hotkey_filter is None
        assert install_calls == []

    def test_installs_a_filter_and_registers_the_default_shortcut(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: True))
        install_calls = []
        monkeypatch.setattr(
            QApplication, "installNativeEventFilter", lambda self, f: install_calls.append(f)
        )
        bind_calls = []
        monkeypatch.setattr(
            platform.current,
            "bind_shortcut",
            lambda shortcut=None: bind_calls.append(shortcut)
            or "Bound Control+Alt+S to start a snip.",
        )
        monkeypatch.setattr(
            platform.current, "registered_shortcut", "Control+Alt+S", raising=False
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.install_hotkey_listener()

        assert isinstance(controller.shortcut.hotkey_filter, HotkeyEventFilter)
        assert install_calls == [controller.shortcut.hotkey_filter]
        # No shortcut passed explicitly -- bind_shortcut()'s own default
        # (fall back to setup_desktop.load_shortcut(), Control+Alt+S the
        # first time) must reach it untouched, the same contract
        # LinuxPlatform.bind_shortcut() already has.
        assert bind_calls == [None]

    def test_a_clash_at_startup_is_reported_through_the_tray_by_name(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: True))
        monkeypatch.setattr(QApplication, "installNativeEventFilter", lambda self, f: None)
        clash_message = (
            "Control+Alt+S is already in use by another application -- "
            "snipux cannot use it too."
        )
        monkeypatch.setattr(
            platform.current, "bind_shortcut", lambda shortcut=None: clash_message
        )
        monkeypatch.setattr(platform.current, "registered_shortcut", None, raising=False)
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        calls = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: calls.append(message),
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.install_hotkey_listener()

        assert calls == [clash_message]

    def test_a_successful_bind_at_startup_is_not_reported(
        self, make_controller, monkeypatch
    ):
        # A clash is the failure this AC is about; a routine successful
        # bind at every startup is not worth a balloon every time -- see
        # TestSnipFlag's own tray-message assertions, which this would
        # otherwise silently inflate.
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: True))
        monkeypatch.setattr(QApplication, "installNativeEventFilter", lambda self, f: None)
        monkeypatch.setattr(
            platform.current,
            "bind_shortcut",
            lambda shortcut=None: "Bound Control+Alt+S to start a snip.",
        )
        monkeypatch.setattr(
            platform.current, "registered_shortcut", "Control+Alt+S", raising=False
        )
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        calls = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: calls.append(message),
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.install_hotkey_listener()

        assert calls == []

    def test_pressing_the_hotkey_starts_a_capture(self, make_controller, monkeypatch):
        # AC: the hotkey works while another application has focus -- there
        # is no window/focus concept anywhere in reaching start_capture()
        # this way, which is the whole point of a WM_HOTKEY thread message
        # rather than a window event.
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: True))
        monkeypatch.setattr(QApplication, "installNativeEventFilter", lambda self, f: None)
        monkeypatch.setattr(
            platform.current,
            "bind_shortcut",
            lambda shortcut=None: "Bound Control+Alt+S to start a snip.",
        )
        monkeypatch.setattr(
            platform.current, "registered_shortcut", "Control+Alt+S", raising=False
        )
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        controller.install_hotkey_listener()
        msg = windows_platform._MSG(message=windows_platform._WM_HOTKEY)

        controller.shortcut.hotkey_filter.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(msg))

        assert isinstance(controller.overlay.window, OverlayWindow)

    def test_settings_saved_rebinds_through_the_platform_seam_on_windows(
        self, make_controller, monkeypatch
    ):
        # AC: changing the shortcut re-registers it without restarting the
        # app -- via platform.current.bind_shortcut(), not the Linux-only
        # setup_desktop.bind_gnome_shortcut() path _on_settings_saved()
        # otherwise takes.
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: True))
        bind_calls = []
        monkeypatch.setattr(
            platform.current,
            "bind_shortcut",
            lambda shortcut=None: bind_calls.append(shortcut)
            or "Bound Control+Alt+X to start a snip.",
        )
        gnome_calls = []
        monkeypatch.setattr(
            setup_desktop,
            "bind_gnome_shortcut",
            lambda *a, **k: gnome_calls.append(a) or "unused",
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller._on_settings_saved()

        assert bind_calls == [None]
        assert gnome_calls == []

    def test_settings_saved_rebinds_through_the_platform_seam_on_linux(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: False))
        bind_calls = []
        monkeypatch.setattr(
            platform.current,
            "bind_shortcut",
            lambda shortcut=None: bind_calls.append(shortcut)
            or "Bound Control+Alt+S in Hyprland.",
        )
        monkeypatch.setattr(
            setup_desktop,
            "bind_gnome_shortcut",
            lambda *a, **k: pytest.fail("Settings bypassed the platform seam"),
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller._on_settings_saved()

        assert bind_calls == [None]


    @pytest.mark.parametrize("reports", ["Bound Control+Alt+S.", "Note: could not bind."])
    def test_settings_saved_leaves_an_unchanged_shortcut_alone(
        self, make_controller, monkeypatch, reports
    ):
        # Rebinding on every Save put back a shortcut changed since in
        # GNOME's own settings. One that failed to take is tried again.
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: False))
        bound = []
        monkeypatch.setattr(
            platform.current, "bind_shortcut", lambda shortcut=None: bound.append(1) or reports
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))
        controller.open_settings()

        controller._on_settings_saved()
        assert bound == []

        setup_desktop.save_shortcut("Control+Alt+K")
        controller._on_settings_saved()
        controller._on_settings_saved()
        controller.settings.dialog.close()
        controller.open_settings()
        controller._on_settings_saved()

        assert len(bound) == (1 if reports.startswith("Bound") else 3)
        controller.settings.dialog.close()


class TestRunFirstLaunchSetup:
    """SNX-95: `AppController.run_first_launch_setup()` is what lets a bare
    `snipux` launch install desktop integration and bind the shortcut
    without anyone having to know to run `--setup` first. Exercised
    directly on a constructed controller here -- `_become_resident()`'s own
    call to it is covered separately, in TestRunResidentApp, the same split
    `install_hotkey_listener()` already has between this file's
    TestWindowsHotkeyIntegration and TestRunResidentApp.
    """

    def test_skips_and_touches_nothing_once_already_recorded_complete(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)

        def install_must_not_be_called(**kwargs):
            raise AssertionError(
                "install_desktop_integration() must not run once already recorded complete"
            )

        monkeypatch.setattr(
            platform.current, "install_desktop_integration", install_must_not_be_called
        )

        def save_must_not_be_called(enabled, cd=None):
            raise AssertionError(
                "save_setup_complete() must not rewrite an already-complete record"
            )

        monkeypatch.setattr(setup_desktop, "save_setup_complete", save_must_not_be_called)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))
        report_calls = []
        monkeypatch.setattr(controller.notices, "say", lambda message: report_calls.append(message))

        controller.run_first_launch_setup()  # must not raise

        assert report_calls == []

    def test_a_shortcut_that_was_not_bound_is_not_announced(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: False)

        monkeypatch.setattr(platform.current, "shortcut_problem", None)

        def install(**kwargs):
            platform.current.shortcut_problem = "it is already taken"
            return 0

        monkeypatch.setattr(platform.current, "install_desktop_integration", install)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)

        controller.run_first_launch_setup()

        assert len(said) == 1
        assert "it is already taken" in said[0] and "starts a snip" not in said[0]

    def test_a_setup_that_failed_is_not_announced_as_done(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: False)
        monkeypatch.setattr(platform.current, "shortcut_problem", None)
        monkeypatch.setattr(
            platform.current, "install_desktop_integration", lambda **kwargs: 1
        )
        targets = []
        monkeypatch.setattr(setup_desktop, "save_integration_target", targets.append)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)

        controller.run_first_launch_setup()

        assert len(said) == 1 and "could not" in said[0] and "starts a snip" not in said[0]
        assert targets == []

    def test_an_upgrade_that_cannot_rebind_the_shortcut_says_so(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(
            first_launch, "integration_target", lambda: "/new/snipux"
        )
        monkeypatch.setattr(setup_desktop, "load_integration_target", lambda cd=None: "/old")
        monkeypatch.setattr(platform.current, "shortcut_problem", None)

        def install(**kwargs):
            platform.current.shortcut_problem = "gsettings not found"
            return 0

        monkeypatch.setattr(platform.current, "install_desktop_integration", install)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)

        controller.run_first_launch_setup()

        assert len(said) == 1 and "gsettings not found" in said[0]

        # Said already, as Windows does before this runs: not twice.
        controller.run_first_launch_setup()
        assert len(said) == 1

    def test_installs_desktop_integration_and_records_completion_on_first_run(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: False)
        install_calls = []
        monkeypatch.setattr(
            platform.current,
            "install_desktop_integration",
            lambda **kwargs: install_calls.append(kwargs) or 0,
        )
        save_calls = []
        monkeypatch.setattr(
            setup_desktop,
            "save_setup_complete",
            lambda enabled, cd=None: save_calls.append(enabled) or True,
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        recorded = []
        monkeypatch.setattr(
            setup_desktop,
            "save_integration_target",
            lambda target, cd=None: recorded.append(target) or True,
        )
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": Path("/opt/snipux")
        )

        controller.run_first_launch_setup()

        assert install_calls == [{}]
        assert save_calls == [True]
        # Recorded alongside "setup ran", so a later launch of a *different*
        # build can tell that the entries are no longer its own.
        assert recorded == [str(Path("/opt/snipux"))]

    def test_reports_what_it_set_up_and_how_to_change_it(self, make_controller, monkeypatch):
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: False)
        monkeypatch.setattr(platform.current, "install_desktop_integration", lambda **kwargs: 0)
        monkeypatch.setattr(setup_desktop, "save_setup_complete", lambda enabled, cd=None: True)
        monkeypatch.setattr(setup_desktop, "load_shortcut", lambda cd=None: "Control+Alt+S")
        monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
        calls = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: calls.append(message),
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()

        # Reported exactly once, and names both halves of the AC: what got
        # set up (the shortcut) and how to change it (Settings).
        assert len(calls) == 1
        assert "Control+Alt+S" in calls[0]
        assert "Settings" in calls[0]

    def test_an_unimplemented_platform_is_reported_and_does_not_stop_the_app(
        self, make_controller, monkeypatch
    ):
        # AC: "a step that cannot run reports why and does not stop the app
        # from starting" -- macOS (SNX-85) has nothing behind the seam yet,
        # and any future platform in the same state must behave the same
        # way: reported, not fatal.
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: False)

        def raise_unimplemented(**kwargs):
            raise platform.UnimplementedPlatformError("macOS", "install_desktop_integration")

        monkeypatch.setattr(
            platform.current, "install_desktop_integration", raise_unimplemented
        )
        save_calls = []
        monkeypatch.setattr(
            setup_desktop,
            "save_setup_complete",
            lambda enabled, cd=None: save_calls.append(enabled) or True,
        )
        monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
        calls = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: calls.append(message),
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()  # must not raise

        assert len(calls) == 1
        assert "macOS" in calls[0]
        # Recorded anyway, so a future launch doesn't re-attempt (and
        # re-report) this on every single startup -- see
        # run_first_launch_setup()'s own docstring.
        assert save_calls == [True]

    def test_repoints_the_entries_when_they_name_a_different_build(
        self, make_controller, monkeypatch
    ):
        # The bug: installing the Windows installer over a pip install (or
        # the .deb over a pipx one) leaves the Start Menu and autostart
        # entries naming the *old* binary, which is still on disk and still
        # runs -- so the next login silently brings back the version the
        # user just replaced. Setup has run, so the "already complete"
        # record alone can never notice.
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(
            setup_desktop, "load_integration_target", lambda cd=None: str(Path("/old/snipux"))
        )
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": Path("/new/snipux")
        )
        install_calls = []
        monkeypatch.setattr(
            platform.current,
            "install_desktop_integration",
            lambda **kwargs: install_calls.append(kwargs) or 0,
        )
        recorded = []
        monkeypatch.setattr(
            setup_desktop,
            "save_integration_target",
            lambda target, cd=None: recorded.append(target) or True,
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))
        report_calls = []
        monkeypatch.setattr(controller.notices, "say", report_calls.append)

        controller.run_first_launch_setup()

        assert install_calls == [{}]
        assert recorded == [str(Path("/new/snipux"))]
        # Silent: the user installed a version and got it. Nothing to say.
        assert report_calls == []

    def test_repoints_entries_written_before_the_target_was_ever_recorded(
        self, make_controller, monkeypatch
    ):
        # Everyone upgrading from a build that predates this record has an
        # empty one, and no way to know whether their entries are stale --
        # so they get the one rewrite that makes them right, once.
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(setup_desktop, "load_integration_target", lambda cd=None: "")
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": Path("/new/snipux")
        )
        install_calls = []
        monkeypatch.setattr(
            platform.current,
            "install_desktop_integration",
            lambda **kwargs: install_calls.append(kwargs) or 0,
        )
        monkeypatch.setattr(
            setup_desktop, "save_integration_target", lambda target, cd=None: True
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()

        assert install_calls == [{}]

    def test_leaves_the_entries_alone_when_they_already_name_this_build(
        self, make_controller, monkeypatch
    ):
        # The overwhelmingly common launch. Rewriting shortcuts and icons on
        # every startup would be work nobody asked for, on the path that
        # decides how fast snipux is there after login.
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": Path("/here/snipux")
        )
        monkeypatch.setattr(
            setup_desktop, "load_integration_target", lambda cd=None: str(Path("/here/snipux"))
        )

        def install_must_not_be_called(**kwargs):
            raise AssertionError("install_desktop_integration() must not re-run for the same build")

        monkeypatch.setattr(
            platform.current, "install_desktop_integration", install_must_not_be_called
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()  # must not raise

    def test_adds_only_the_editors_entries_after_an_upgrade(self, make_controller, monkeypatch):
        # An upgrade from a snipux without the editors' launcher entries:
        # same build path, older revision. Those entries arrive once, on
        # the first launch, with nobody having to run --setup again -- and
        # nothing else is rewritten, so a shortcut rebound in GNOME or an
        # autostart entry the user deleted stays the way they left it.
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": Path("/here/snipux")
        )
        monkeypatch.setattr(
            setup_desktop, "load_integration_target", lambda cd=None: str(Path("/here/snipux"))
        )
        monkeypatch.setattr(setup_desktop, "load_integration_revision", lambda cd=None: 1)
        def full_setup_must_not_run(**kwargs):
            raise AssertionError("a revision-only upgrade must not redo the shortcut or autostart")

        monkeypatch.setattr(
            platform.current, "install_desktop_integration", full_setup_must_not_run
        )
        editor_calls = []
        monkeypatch.setattr(
            platform.current,
            "install_editor_integration",
            lambda: editor_calls.append(True) or 0,
        )
        revisions = []
        monkeypatch.setattr(
            setup_desktop,
            "save_integration_revision",
            lambda revision, cd=None: revisions.append(revision) or True,
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()

        assert editor_calls == [True]
        assert revisions == [setup_desktop.INTEGRATION_REVISION]

    def test_a_failed_editor_setup_is_tried_again_next_launch(self, make_controller, monkeypatch):
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": Path("/here/snipux")
        )
        monkeypatch.setattr(
            setup_desktop, "load_integration_target", lambda cd=None: str(Path("/here/snipux"))
        )
        monkeypatch.setattr(setup_desktop, "load_integration_revision", lambda cd=None: 1)
        monkeypatch.setattr(platform.current, "install_editor_integration", lambda: 1)

        def must_not_record(revision, cd=None):
            raise AssertionError("a failed setup must not be recorded as done")

        monkeypatch.setattr(setup_desktop, "save_integration_revision", must_not_record)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()  # must not raise

    def test_a_build_that_cannot_locate_itself_repoints_nothing(
        self, make_controller, monkeypatch
    ):
        # `find_console_script()` returning None means we cannot say where
        # this build lives -- which is not evidence that the entries are
        # wrong, and rewriting them with a guess would be worse than the
        # stale entry it is trying to fix.
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(setup_desktop, "find_console_script", lambda name="snipux": None)
        monkeypatch.setattr(
            setup_desktop, "load_integration_target", lambda cd=None: str(Path("/old/snipux"))
        )

        def install_must_not_be_called(**kwargs):
            raise AssertionError("install_desktop_integration() must not run on a guess")

        monkeypatch.setattr(
            platform.current, "install_desktop_integration", install_must_not_be_called
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()  # must not raise

    def test_an_unimplemented_platform_repoints_nothing_and_does_not_stop_the_app(
        self, make_controller, monkeypatch
    ):
        # macOS (SNX-85) never wrote an entry to re-point, and a stale
        # record must not turn that into a crash on the resident launch --
        # the same "a step that cannot run does not stop the app" rule the
        # first-run branch above already follows.
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": Path("/new/snipux")
        )
        monkeypatch.setattr(
            setup_desktop, "load_integration_target", lambda cd=None: str(Path("/old/snipux"))
        )

        def raise_unimplemented(**kwargs):
            raise platform.UnimplementedPlatformError("macOS", "install_desktop_integration")

        monkeypatch.setattr(
            platform.current, "install_desktop_integration", raise_unimplemented
        )

        def save_must_not_be_called(target, cd=None):
            raise AssertionError("nothing was re-pointed, so there is nothing to record")

        monkeypatch.setattr(setup_desktop, "save_integration_target", save_must_not_be_called)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()  # must not raise


class TestACaptureIsConfirmed:
    """A snip that dismisses leaves nothing on screen to say it worked.

    The overlay's own toast is raised by `copy()`/`save()` and then taken
    down by `hideEvent` in the same turn of the event loop, because both
    callers close the window immediately -- so it has never actually been
    visible for a dismissing snip. `instant` is the worst case: no bar, no
    overlay, no window, just a flicker.
    """

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 400, 300)],
        )

    def _reported(self, controller, monkeypatch):
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)
        return said

    def test_a_copy_says_so(self, make_controller, monkeypatch):
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "edit"
        )
        controller = self._controller(make_controller)
        controller.start_capture()
        said = self._reported(controller, monkeypatch)
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.copy()

        assert said == ["Copied to clipboard"]

    def test_a_failed_save_says_so_and_keeps_the_snip(self, make_controller, monkeypatch):
        # It used to say "Copied to clipboard" while nothing had been
        # copied or saved -- the overlay's own "Could not save" toast died
        # with the window.
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "edit"
        )

        def refuse(image, directory):
            raise PermissionError("access denied")

        monkeypatch.setattr(overlay_module.output, "save_image", refuse)
        controller = self._controller(make_controller)
        controller.start_capture()
        said = self._reported(controller, monkeypatch)
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))
        QGuiApplication.clipboard().clear()

        controller.overlay.window.save()

        assert len(said) == 1
        assert "Could not save" in said[0] and "access denied" in said[0]
        assert QGuiApplication.clipboard().image().size() == QSize(100, 80)
        for review in controller.editors.reviews:
            review.discard_unsaved_work()
            review.close()

    def test_a_failed_save_is_reported_even_when_review_opens(
        self, make_controller, monkeypatch
    ):
        # The review window shows the snip, not that its file never landed.
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "review"
        )

        def refuse(image, directory):
            raise PermissionError("access denied")

        monkeypatch.setattr(overlay_module.output, "save_image", refuse)
        controller = self._controller(make_controller)
        controller.start_capture()
        said = self._reported(controller, monkeypatch)
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.save()

        assert any("Could not save" in line for line in said)
        assert len(controller.editors.reviews) == 1
        for review in controller.editors.reviews:
            review.discard_unsaved_work()
            review.close()

    def test_an_instant_capture_says_so_too(self, make_controller, monkeypatch):
        # The case that prompted this: the destination that shows no bar
        # and no overlay, so the screen simply flickers.
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "instant"
        )
        controller = self._controller(make_controller)
        controller.start_capture()
        said = self._reported(controller, monkeypatch)

        controller.overlay.window._commit_selection(QRect(10, 10, 100, 80))

        assert said == ["Copied to clipboard"]

    def test_a_save_names_where_it_went(self, make_controller, monkeypatch, tmp_path):
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "save"
        )
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        controller = self._controller(make_controller)
        controller.start_capture()
        said = self._reported(controller, monkeypatch)
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.save()

        assert len(said) == 1
        # The configured save folder -- `_recordings_land_in_a_temp_folder`
        # points it at tmp_path -- not a hardcoded ~/Pictures/snipux. Save
        # used to ignore the setting entirely.
        assert said[0].startswith(f"Saved to {tmp_path.name}/")
        assert said[0].endswith(".png")

    def test_a_cancelled_snip_says_nothing(self, make_controller, monkeypatch):
        # Esc is not a capture, so there is nothing to confirm.
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "edit"
        )
        controller = self._controller(make_controller)
        controller.start_capture()
        said = self._reported(controller, monkeypatch)
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.close()

        assert said == []

    def test_a_snip_opening_the_review_window_is_not_also_announced(
        self, make_controller, monkeypatch
    ):
        # It announces itself by opening a window; a balloon as well would
        # be telling the user what they are already looking at.
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "review"
        )
        controller = self._controller(make_controller)
        controller.start_capture()
        said = self._reported(controller, monkeypatch)
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.copy()

        assert len(controller.editors.reviews) == 1
        assert said == []


class TestASaveLandsAfterItsOverlayHasGone:
    """Save and Open close the overlay first and write the file after, so
    the controller hears about the capture with no overlay left to ask --
    and must not hear about a file before it exists."""

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 400, 300)],
        )

    @pytest.fixture
    def writing(self, monkeypatch, tmp_path):
        """The background write, held until the test lets it go."""
        folder = tmp_path / "snips"
        monkeypatch.setattr(overlay_module.setup_desktop, "load_save_folder", lambda *a, **k: folder)
        state = SimpleNamespace(folder=folder, go=threading.Event(), error=None)
        really_write = overlay_module.output.write_image

        def write_image(image, path):
            assert state.go.wait(10), "the test never let the write finish"
            if state.error is not None:
                raise state.error
            really_write(image, path)

        monkeypatch.setattr(overlay_module.output, "write_image", write_image)
        yield state
        state.go.set()
        self._landed()

    def _landed(self):
        deadline = time.monotonic() + 10
        while overlay_module.output.saves_in_flight():
            assert time.monotonic() < deadline, "the save never reported back"
            QTest.qWait(1)

    def _snip(self, controller, monkeypatch, after):
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture", lambda cd=None: after
        )
        controller.start_capture()
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)
        overlay = controller.overlay.window
        overlay.set_selection(QRect(10, 10, 100, 80))
        return overlay, said

    def test_nothing_is_said_or_listed_until_the_file_exists(
        self, make_controller, monkeypatch, writing
    ):
        controller = self._controller(make_controller)
        overlay, said = self._snip(controller, monkeypatch, "edit")

        overlay._bar.saveRequested.emit()

        assert controller.overlay.window is None
        assert said == []
        assert setup_desktop.load_recent_captures() == []
        writing.go.set()
        self._landed()
        [path] = writing.folder.iterdir()
        assert said == [f"Saved to {path.parent.name}/{path.name}"]
        assert setup_desktop.load_recent_captures() == [path]

    def test_a_save_opens_no_review_window_though_settings_ask_for_one(
        self, make_controller, monkeypatch, writing
    ):
        # With the overlay gone the controller used to fall back to the
        # stored preference -- which is not what this snip chose.
        monkeypatch.setattr(setup_desktop, "load_review_window", lambda cd=None: True)
        controller = self._controller(make_controller)
        overlay, said = self._snip(controller, monkeypatch, "edit")

        overlay._bar.saveRequested.emit()
        writing.go.set()
        self._landed()

        assert controller.editors.reviews == []
        assert len(said) == 1 and said[0].startswith("Saved to ")

    def test_open_shows_the_review_window_with_the_written_file(
        self, make_controller, monkeypatch, writing
    ):
        monkeypatch.setattr(setup_desktop, "load_review_window", lambda cd=None: False)
        controller = self._controller(make_controller)
        overlay, _said = self._snip(controller, monkeypatch, "edit")

        overlay._bar.openRequested.emit()
        assert controller.editors.reviews == []
        writing.go.set()
        self._landed()

        [review] = controller.editors.reviews
        [path] = writing.folder.iterdir()
        assert path.is_file()
        review.close()

    def test_a_newer_snip_does_not_decide_what_an_older_save_does(
        self, make_controller, monkeypatch, writing
    ):
        controller = self._controller(make_controller)
        overlay, _said = self._snip(controller, monkeypatch, "edit")
        overlay._bar.saveRequested.emit()
        # The next snip is already open, and headed for the review window,
        # when the first one's file lands.
        newer, _ = self._snip(controller, monkeypatch, "review")

        writing.go.set()
        self._landed()

        assert controller.editors.reviews == []
        newer.close()

    def test_a_write_that_fails_says_so_and_keeps_the_snip(
        self, make_controller, monkeypatch, writing
    ):
        writing.error = PermissionError("access denied")
        controller = self._controller(make_controller)
        overlay, said = self._snip(controller, monkeypatch, "edit")
        QGuiApplication.clipboard().clear()

        overlay._bar.saveRequested.emit()
        writing.go.set()
        self._landed()

        assert len(said) == 1
        assert "Could not save" in said[0] and "access denied" in said[0]
        # A closed overlay's copy may never reach a Wayland clipboard: the
        # snip is in a window of its own, and nothing claims it was copied.
        assert "clipboard" not in said[0]
        [review] = controller.editors.reviews
        assert review._canvas.rendered_image().size() == QSize(100, 80)
        # The only place it is, so closing it asks.
        assert review.has_unsaved_work
        review.discard_unsaved_work()
        review.close()
        assert setup_desktop.load_recent_captures() == []


class TestReviewWindowIntegration:
    """The review window is off unless Settings turns it on, and opens only
    for a real capture -- never for a cancelled snip.
    """

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 400, 300)],
        )

    def test_no_window_opens_when_the_setting_is_off(self, make_controller, monkeypatch):
        monkeypatch.setattr(overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "clip")
        controller = self._controller(make_controller)
        controller.start_capture()
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.copy()

        assert controller.editors.reviews == []

    def test_a_window_opens_when_the_setting_is_on(self, make_controller, monkeypatch):
        monkeypatch.setattr(overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "review")
        controller = self._controller(make_controller)
        controller.start_capture()
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.copy()

        assert len(controller.editors.reviews) == 1

    def test_cancelling_a_snip_opens_nothing(self, make_controller, monkeypatch):
        # Esc is not a capture. _on_captured fires from copy()/save() only,
        # never from the dismissal hook that every ending routes through.
        monkeypatch.setattr(overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "review")
        controller = self._controller(make_controller)
        controller.start_capture()
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.close()

        assert controller.editors.reviews == []

    def test_the_setting_is_read_fresh_for_each_snip(self, make_controller, monkeypatch):
        # Toggling it in Settings should take effect on the next snip, not
        # the next launch.
        enabled = [False]
        monkeypatch.setattr(overlay_module.setup_desktop, "load_after_capture",
                            lambda cd=None: "review" if enabled[0] else "clip")
        controller = self._controller(make_controller)
        controller.start_capture()
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))
        controller.overlay.window.copy()
        assert controller.editors.reviews == []

        enabled[0] = True
        # A whole new snip, not another copy off the stale overlay: the
        # chooser reads the setting when it opens, so that is the moment
        # the toggle has to be picked up. The first session has to end
        # first or start_capture just surfaces the overlay already open.
        controller.overlay.window.close()
        controller.start_capture()
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))
        controller.overlay.window.copy()

        assert len(controller.editors.reviews) == 1

    def test_several_snips_leave_several_windows_open(self, make_controller, monkeypatch):
        monkeypatch.setattr(overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "review")
        controller = self._controller(make_controller)
        controller.start_capture()
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.copy()
        controller.overlay.window.copy()

        assert len(controller.editors.reviews) == 2

    def test_a_closed_window_is_forgotten(self, make_controller, monkeypatch):
        # Otherwise a long session accumulates every snip it ever took.
        monkeypatch.setattr(overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "review")
        controller = self._controller(make_controller)
        controller.start_capture()
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))
        controller.overlay.window.copy()

        controller.editors.reviews[0].close()

        assert controller.editors.reviews == []


class TestClosedWindowsAreReleased:
    """A closed pin, review window or player goes at once, with the
    full-size picture it holds. Each used to be kept alive by its own
    `closed` connection -- a lambda holding the window, held by the window
    -- until Python's cycle collector happened to run, if it could see the
    cycle at all. Nothing here calls `gc.collect()`.
    """

    @staticmethod
    def _controller(make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )

    @staticmethod
    def _close_and_let_the_loop_turn(windows):
        """Closes the one window in `windows` and returns a weak reference
        to it, with no strong one left behind in the test."""
        gone = weakref.ref(windows[0])
        windows[0].close()
        # The controller answers with a fresh list of what is open in the
        # editor, so this one would go on holding it.
        windows.clear()
        # Twice: a page of the editor window is let go of on one turn and
        # collected on the next.
        QCoreApplication.processEvents()
        QCoreApplication.processEvents()
        return gone

    def test_a_closed_pin_is_gone(self, make_controller):
        controller = self._controller(make_controller)
        controller.pins.show(make_image(), QRect(10, 10, 100, 80))

        gone = self._close_and_let_the_loop_turn(controller.pins.windows)

        assert controller.pins.windows == []
        assert gone() is None

    def test_a_closed_screenshot_is_gone(self, make_controller, tmp_path):
        controller = self._controller(make_controller)
        target = tmp_path / "shot.png"
        QImage(16, 9, QImage.Format.Format_RGB32).save(str(target), "PNG")
        controller.open_path(target)

        gone = self._close_and_let_the_loop_turn(controller.editors.reviews)

        assert controller.editors.reviews == []
        # The window is still open, so it must not be what is holding it.
        assert controller.editors.window is not None
        assert gone() is None

    def test_a_closed_recording_is_gone(self, make_controller, tmp_path):
        controller = self._controller(make_controller)
        target = tmp_path / "clip.mp4"
        target.write_bytes(b"")
        controller.open_path(target)

        gone = self._close_and_let_the_loop_turn(controller.editors.players)

        assert controller.editors.players == []
        assert gone() is None

    def test_a_closed_editor_window_takes_what_was_open_in_it(self, make_controller, tmp_path):
        controller = self._controller(make_controller)
        target = tmp_path / "shot.png"
        QImage(16, 9, QImage.Format.Format_RGB32).save(str(target), "PNG")
        controller.open_path(target)
        page = weakref.ref(controller.editors.reviews[0])
        window = weakref.ref(controller.editors.window)

        controller.editors.window.close()
        QCoreApplication.processEvents()
        QCoreApplication.processEvents()

        assert controller.editors.window is None
        assert (page(), window()) == (None, None)


class TestOpenImagePath:
    """`AppController.open_image_path` -- what `snipux PATH` and a
    socket-forwarded PATH both end up calling once this instance is (or
    becomes) the resident one. `TestOpenPathArgument` covers the CLI shape
    that reaches it.
    """

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )

    @staticmethod
    def _write_png(path: Path, width: int, height: int) -> None:
        image = QImage(width, height, QImage.Format.Format_RGB32)
        image.fill(FILL_COLOR)
        assert image.save(str(path), "PNG")

    def test_opens_a_review_window_at_the_images_own_dimensions(
        self, make_controller, tmp_path
    ):
        controller = self._controller(make_controller)
        target = tmp_path / "photo.png"
        self._write_png(target, 300, 150)

        controller.editors.open_image(target)

        assert len(controller.editors.reviews) == 1
        assert controller.editors.reviews[0].title_detail.text() == "300 × 150"

    def test_titles_the_window_with_the_filename(self, make_controller, tmp_path):
        controller = self._controller(make_controller)
        target = tmp_path / "photo from a friend.png"
        self._write_png(target, 20, 20)

        controller.editors.open_image(target)

        assert controller.editors.reviews[0].title_label.text() == "photo from a friend.png"

    def test_several_paths_leave_several_windows_open(self, make_controller, tmp_path):
        controller = self._controller(make_controller)
        first = tmp_path / "first.png"
        second = tmp_path / "second.png"
        self._write_png(first, 10, 10)
        self._write_png(second, 10, 10)

        controller.editors.open_image(first)
        controller.editors.open_image(second)

        assert len(controller.editors.reviews) == 2

    def test_a_non_image_file_is_rejected_with_its_message_and_opens_nothing(
        self, make_controller, monkeypatch, tmp_path
    ):
        # Same "force the tray branch" reasoning as the failed-capture test
        # above this one's own equivalent for --snip: the no-tray fallback
        # for this same failure path is covered separately below.
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        calls = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: calls.append(message),
        )
        controller = self._controller(make_controller)
        target = tmp_path / "notes.txt"
        target.write_text("this is not an image")

        controller.editors.open_image(target)

        assert controller.editors.reviews == []
        assert len(calls) == 1
        assert "notes.txt" in calls[0]

    def test_a_missing_file_is_rejected_with_its_message_and_opens_nothing(
        self, make_controller, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        calls = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: calls.append(message),
        )
        controller = self._controller(make_controller)
        target = tmp_path / "does-not-exist.png"

        controller.editors.open_image(target)

        assert controller.editors.reviews == []
        assert len(calls) == 1
        assert "does-not-exist.png" in calls[0]

    def test_a_rejected_file_is_reported_on_stdout_with_no_tray(
        self, make_controller, monkeypatch, tmp_path, capsys
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False)
        )
        controller = self._controller(make_controller)
        target = tmp_path / "does-not-exist.png"

        controller.editors.open_image(target)

        assert controller.editors.reviews == []
        assert "does-not-exist.png" in capsys.readouterr().out


class TestOpenPathRoutesByType:
    """`AppController.open_path` -- what `snipux PATH` reaches in the
    resident, whether this process became it or the path was forwarded.
    A recording goes to the player and anything else to the review window.
    """

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )

    @pytest.mark.parametrize("name", ["clip.mp4", "clip.webm", "clip.MKV", "clip.mov"])
    def test_a_recording_opens_in_the_player(self, make_controller, monkeypatch, tmp_path, name):
        controller = self._controller(make_controller)
        opened = []
        monkeypatch.setattr(controller.editors, "open_player", opened.append)
        target = tmp_path / name
        target.write_bytes(b"")

        controller.open_path(target)

        assert opened == [target]
        assert controller.editors.reviews == []

    def test_an_image_opens_in_the_review_window(self, make_controller, monkeypatch, tmp_path):
        controller = self._controller(make_controller)
        monkeypatch.setattr(
            controller.editors, "open_player", lambda path: pytest.fail("not a recording")
        )
        target = tmp_path / "shot.png"
        QImage(12, 10, QImage.Format.Format_RGB32).save(str(target), "PNG")

        controller.open_path(target)

        assert [review.title_label.text() for review in controller.editors.reviews] == ["shot.png"]

    def test_a_forwarded_recording_opens_in_the_player(self, make_controller, monkeypatch, tmp_path):
        state = make_transport_state()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(state),
        )
        opened = []
        monkeypatch.setattr(controller.editors, "open_player", opened.append)
        target = tmp_path / "clip.webm"
        target.write_bytes(b"")
        state["claimed"] = True

        FakeTransport(state).send_open_request(target)

        assert opened == [target]

    def test_a_missing_file_is_reported_and_opens_nothing(
        self, make_controller, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        calls = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: calls.append(message),
        )
        controller = self._controller(make_controller)
        monkeypatch.setattr(
            controller.editors, "open_player", lambda path: pytest.fail("nothing to play")
        )

        controller.open_path(tmp_path / "gone.mp4")

        assert controller.editors.reviews == []
        assert len(calls) == 1
        assert "gone.mp4" in calls[0]


class _FakeFileDrop:
    """What an editor's `dropEvent` reads off a real drop of one file."""

    def __init__(self, path: Path):
        self._mime = QMimeData()
        self._mime.setUrls([QUrl.fromLocalFile(str(path))])

    def mimeData(self):
        return self._mime

    def acceptProposedAction(self) -> None:
        pass


class TestOpenEditor:
    """A forwarded `--editor`, or either flag it replaced, opens the editor
    window in the resident, and everything opened afterwards joins it."""

    @staticmethod
    def _controller(make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )

    @pytest.mark.parametrize("editor", ["image", "video"])
    def test_a_forwarded_request_opens_the_editor(self, make_controller, editor):
        state = make_transport_state()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(state),
        )
        state["claimed"] = True

        FakeTransport(state).send_editor_request(editor)

        assert controller.editors.window.isVisible()

    def test_a_screenshot_and_a_recording_share_one_window(self, make_controller, tmp_path):
        controller = self._controller(make_controller)
        shot = tmp_path / "shot.png"
        QImage(16, 9, QImage.Format.Format_RGB32).save(str(shot), "PNG")
        clip = tmp_path / "clip.mp4"
        clip.write_bytes(b"")

        controller.open_path(shot)
        window = controller.editors.window
        controller.open_path(clip)

        assert controller.editors.window is window
        assert [page.document_path for page in window.pages] == [shot, clip]
        assert window.current_page is controller.editors.players[0]

    def test_a_file_already_open_is_shown_rather_than_opened_twice(
        self, make_controller, tmp_path
    ):
        controller = self._controller(make_controller)
        paths = [tmp_path / "one.png", tmp_path / "two.png"]
        for path in paths:
            QImage(16, 9, QImage.Format.Format_RGB32).save(str(path), "PNG")
            controller.open_path(path)

        controller.open_path(paths[0])

        assert len(controller.editors.reviews) == 2
        assert controller.editors.window.current_page is controller.editors.reviews[0]

    def test_a_dropped_file_opens_beside_what_is_open(self, make_controller, tmp_path):
        controller = self._controller(make_controller)
        controller.open_editor()
        shot = tmp_path / "shot.png"
        QImage(12, 8, QImage.Format.Format_RGB32).save(str(shot), "PNG")
        clip = tmp_path / "clip.mp4"
        clip.write_bytes(b"")

        controller.editors.window.dropEvent(_FakeFileDrop(shot))
        controller.editors.window.dropEvent(_FakeFileDrop(clip))

        assert [review.title_label.text() for review in controller.editors.reviews] == ["shot.png"]
        assert [player.path for player in controller.editors.players] == [clip]

    def test_closing_it_lets_it_go(self, make_controller):
        controller = self._controller(make_controller)
        controller.open_editor()

        controller.editors.window.close()

        assert controller.editors.window is None

    def test_a_clip_exported_from_it_joins_recent(
        self, make_controller, monkeypatch, tmp_path
    ):
        # The only trace of a trimmed clip was a status line that faded.
        controller = self._controller(make_controller)
        added = []
        monkeypatch.setattr(setup_desktop, "add_recent_capture", added.append)
        rebuilt = []
        controller.saves_menu.rebuilt.connect(lambda: rebuilt.append(True))
        clip = tmp_path / "clip.mp4"
        clip.write_bytes(b"")
        controller.open_path(clip)
        trimmed = tmp_path / "clip (trimmed).mp4"

        controller.editors.players[0].exported.emit(str(trimmed))

        assert added == [trimmed]
        assert rebuilt == [True]

    def test_a_save_shows_up_in_the_open_editor(self, make_controller, tmp_path):
        controller = self._controller(make_controller)
        controller.open_editor()
        path = tmp_path / "snip.png"
        make_image().save(str(path), "PNG")

        controller.captured.on_captured(make_image(), path, outcome="edit")

        assert list(controller.editors.window._recent_tiles) == [path]


class TestChooserKindIntegration:
    """SNX-120: the stills/record switch has to remember which side was
    last used *across snips*, not just across a `reopen()` on one live
    `Chooser` -- `start_capture` builds a whole new `OverlayWindow` (and so
    a whole new `Chooser`) each time, so nothing survives a session ending
    unless it is read from and written to disk, the same as `after_capture`
    already is.
    """

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 400, 300)],
        )

    def test_a_fresh_snip_opens_on_stills(self, make_controller):
        controller = self._controller(make_controller)

        controller.start_capture()

        assert controller.overlay.window._chooser.kind == "stills"

    def test_the_snip_after_a_recording_one_opens_on_stills_again(self, make_controller):
        # The side is deliberately not remembered: a snip that starts filming
        # because the session before was a recording is the bug this stops.
        controller = self._controller(make_controller)
        controller.start_capture()
        controller.overlay.window._chooser.set_kind("record")
        controller.overlay.window.close()

        controller.start_capture()

        assert controller.overlay.window._chooser.kind == "stills"


class TestQApplicationLifetime:
    """The QApplication must exist -- and stay alive -- before a transport
    claims its socket.

    QLocalServer's socket notifier binds to the thread's event dispatcher at
    construction. With no live QApplication there is no dispatcher, and
    building one afterwards orphans the notifier rather than adopting it:
    newConnection never fires again, so a resident accepts no forwarded
    requests and `snipux --snip` -- the keyboard shortcut's only caller --
    does nothing at all, silently, for the life of the process.
    """

    def test_the_qapplication_is_held_beyond_the_callers_scope(self):
        # The original bug was subtler than the ordering: _ensure_qapplication
        # built one and returned it, run_resident_app discarded the return
        # value, and PyQt collected it before try_claim() ran -- the same
        # foot-gun this file documents for parentless widgets.
        returned = ensure_qapplication()

        assert resident._QAPPLICATION is returned
        assert QApplication.instance() is returned

    def test_it_survives_a_garbage_collection_between_use_sites(self):
        import gc

        ensure_qapplication()
        gc.collect()

        assert QApplication.instance() is not None

    def test_it_reuses_an_existing_instance(self):
        first = ensure_qapplication()
        second = ensure_qapplication()

        assert first is second


class TestSnipRequestProtocol:
    """A liveness probe and a capture request both connect; only one of them
    means "take a snip".
    """

    def test_a_bare_connection_is_not_a_request(self, tmp_path):
        # try_claim() probes by connecting. When a connection alone was the
        # request, every probe fired a capture on the resident -- including
        # --snip's own probe moments before its real request, which is why
        # one keypress delivered two.
        name = f"snipux-test-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        fired = []
        server.listen(lambda: fired.append(True), lambda: None, lambda path: None, lambda editor: None)

        probe = QLocalSocketTransport(name)
        assert probe.try_claim() is False  # the probe connects, then gives up
        QApplication.processEvents()
        QTest.qWait(50)
        QApplication.processEvents()

        assert fired == [], "a liveness probe must not trigger a capture"

    @skip_on_windows(
        "Client and server in one process. On Windows' named-pipe "
        "QLocalSocket backend a write only completes when the event loop "
        "runs, and the client socket in `_send()` is gone before it does, "
        "so the byte never leaves. A real launcher is another process; "
        "test_another_process_gets_an_ack_for_an_editor_request covers "
        "that path on Windows too."
    )
    def test_a_real_request_is_delivered(self, tmp_path):
        name = f"snipux-test-req-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        fired = []
        server.listen(lambda: fired.append(True), lambda: None, lambda path: None, lambda editor: None)

        client = QLocalSocketTransport(name)
        client.send_snip_request()
        for _ in range(20):
            QApplication.processEvents()
            QTest.qWait(20)
            if fired:
                break

        assert fired == [True]

    @skip_on_windows(
        "Same nested-wait timing gap test_a_real_request_is_delivered "
        "documents for the snip byte -- the settings byte goes through the "
        "identical _accept() path, on the identical Windows named-pipe "
        "backend."
    )
    def test_a_settings_request_is_delivered_and_never_fires_a_snip(self, tmp_path):
        # SNX-78: --settings and --snip share one connection handler
        # (`_accept()`), dispatching on which byte arrived -- proving the
        # settings byte reaches `on_settings_request`, and only that
        # callback, is what proves the dispatch (not just the byte) is
        # correct.
        name = f"snipux-test-settings-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        snip_fired, settings_fired = [], []
        server.listen(
            lambda: snip_fired.append(True),
            lambda: settings_fired.append(True),
            lambda path: None,
            lambda editor: None,
        )

        client = QLocalSocketTransport(name)
        client.send_settings_request()
        for _ in range(20):
            QApplication.processEvents()
            QTest.qWait(20)
            if settings_fired:
                break

        assert settings_fired == [True]
        assert snip_fired == []

    @skip_on_windows(
        "Same nested-wait timing gap test_a_real_request_is_delivered "
        "documents for the snip byte -- an open request goes through the "
        "identical _accept() path, on the identical Windows named-pipe "
        "backend."
    )
    def test_an_open_request_is_delivered_and_never_fires_a_snip_or_settings(self, tmp_path):
        name = f"snipux-test-open-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        snip_fired, settings_fired, opened = [], [], []
        server.listen(
            lambda: snip_fired.append(True),
            lambda: settings_fired.append(True),
            lambda path: opened.append(path),
            lambda editor: None,
        )

        client = QLocalSocketTransport(name)
        target = tmp_path / "shot.png"
        client.send_open_request(target)
        for _ in range(20):
            QApplication.processEvents()
            QTest.qWait(20)
            if opened:
                break

        assert opened == [target]
        assert snip_fired == []
        assert settings_fired == []

    @pytest.mark.parametrize("editor", ["image", "video"])
    def test_another_process_gets_an_ack_for_an_editor_request(self, tmp_path, editor):
        # From a second process, so this one's event loop can run the
        # resident's side while the client waits for the ack.
        name = f"snipux-test-ack-{editor}-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        heard = []
        server.listen(lambda: None, lambda: None, lambda path: None, heard.append)
        root = Path(__file__).resolve().parent.parent
        code = (
            f"import sys; sys.path.insert(0, {str(root)!r}); "
            "from PyQt6.QtCore import QCoreApplication; qt = QCoreApplication([]); "
            "from snipux.app.local_socket import QLocalSocketTransport; "
            f"print(QLocalSocketTransport({name!r}).send_editor_request({editor!r}))"
        )
        client = subprocess.Popen(
            [sys.executable, "-c", code], cwd=root, stdout=subprocess.PIPE, text=True
        )
        deadline = time.monotonic() + 30
        while client.poll() is None and time.monotonic() < deadline:
            QApplication.processEvents()
            QTest.qWait(10)

        assert client.stdout.read().strip() == "Delivery.ACKNOWLEDGED"
        assert heard == [editor]

    def test_the_ack_outlives_a_launcher_slow_to_read_it(self, tmp_path):
        # A resident that hangs up first takes the ack with it on Windows,
        # so the launcher is the one that does.
        name = f"snipux-test-slow-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        heard = []
        server.listen(lambda: None, lambda: None, lambda path: None, heard.append)
        root = Path(__file__).resolve().parent.parent
        code = (
            f"import sys, time; sys.path.insert(0, {str(root)!r}); "
            "from PyQt6.QtCore import QCoreApplication; qt = QCoreApplication([]); "
            "from snipux import handoff; "
            "from snipux.app.local_socket import QLocalSocketTransport; "
            f"s = QLocalSocketTransport({name!r})._connect(); "
            "s.write(handoff.EDITOR_REQUESTS['image']); s.waitForBytesWritten(1000); "
            "time.sleep(1); "
            "print(s.state() == s.LocalSocketState.ConnectedState, "
            "bool(s.bytesAvailable()) or s.waitForReadyRead(5000), bytes(s.readAll()))"
        )
        client = subprocess.Popen(
            [sys.executable, "-c", code], cwd=root, stdout=subprocess.PIPE, text=True
        )
        deadline = time.monotonic() + 30
        while client.poll() is None and time.monotonic() < deadline:
            QApplication.processEvents()
            QTest.qWait(10)

        assert client.stdout.read().strip() == f"True True {handoff.ACK!r}"
        assert heard == ["image"]

    @skip_on_windows(
        "Same nested-wait timing gap test_a_real_request_is_delivered "
        "documents for the snip byte -- an editor request goes through the "
        "identical _accept() path, on the identical Windows named-pipe "
        "backend."
    )
    @pytest.mark.parametrize("editor", ["image", "video"])
    def test_an_editor_request_is_delivered_and_nothing_else(self, tmp_path, editor):
        name = f"snipux-test-editor-{editor}-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        heard = []
        server.listen(
            lambda: heard.append("snip"),
            lambda: heard.append("settings"),
            lambda path: heard.append(path),
            heard.append,
        )

        # Its ack cannot arrive while this one thread is blocked waiting
        # for it -- `test_a_resident_acknowledges_an_editor_request` waits
        # from a second process instead.
        QLocalSocketTransport(name).send_editor_request(editor)
        for _ in range(20):
            QApplication.processEvents()
            QTest.qWait(20)
            if heard:
                break

        assert heard == [editor]


class TestASecondRequestSurfacesTheOverlay:
    """A snip request while one is already open used to be a silent no-op.

    An overlay the user has lost track of then turns every later press of
    the shortcut into nothing at all, with no clue why -- indistinguishable
    from the keybinding having stopped working, and reported as exactly
    that.
    """

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 400, 300)],
        )

    def test_it_does_not_open_a_second_overlay(self, make_controller):
        controller = self._controller(make_controller)
        controller.start_capture()
        first = controller.overlay.window

        controller.start_capture()

        assert controller.overlay.window is first

    def test_it_reveals_an_overlay_still_inside_its_opacity_delay(self, make_controller):
        # Raising something still transparent would look like nothing
        # happening, which is the whole complaint.
        controller = self._controller(make_controller)
        controller.start_capture()
        controller.overlay.window.setWindowOpacity(0.0)

        controller.start_capture()

        assert controller.overlay.window.windowOpacity() == 1.0

    def test_a_request_after_it_closes_opens_a_fresh_one(self, make_controller):
        controller = self._controller(make_controller)
        controller.start_capture()
        first = controller.overlay.window
        first.close()

        controller.start_capture()

        assert controller.overlay.window is not None
        assert controller.overlay.window is not first


class TestTheHotkeyCannotBeLeftDead:
    """Ways the capture hotkey used to stop doing anything until snipux was
    restarted: something failed and left state saying a snip or a stop was
    still under way."""

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 400, 300)],
        )

    def test_a_snip_left_hidden_is_replaced_by_the_next_press(self, make_controller):
        controller = self._controller(make_controller)
        controller.start_capture()
        stuck = controller.overlay.window
        stuck.hide()

        controller.start_capture()

        assert controller.overlay.window is not None
        assert controller.overlay.window is not stuck
        assert controller.overlay.window.isVisible()

    def test_a_snip_hidden_for_its_delay_is_left_counting(self, make_controller, monkeypatch):
        controller = self._controller(make_controller)
        controller.start_capture()
        waiting = controller.overlay.window
        waiting.hide()
        monkeypatch.setattr(type(waiting), "counting_down", property(lambda self: True))

        controller.start_capture()

        assert controller.overlay.window is waiting

    def test_a_delayed_snip_that_fails_to_reopen_ends_the_session(
        self, make_controller, monkeypatch
    ):
        controller = self._controller(make_controller)
        controller.start_capture()
        overlay = controller.overlay.window
        overlay.hide()

        def broken(*_args, **_kwargs):
            raise ValueError("replace_frame broke")

        monkeypatch.setattr(overlay, "replace_frame", broken)

        with pytest.raises(ValueError):
            overlay._finish_delayed_capture()

        assert controller.overlay.window is None

    def test_a_stop_that_fails_unexpectedly_still_frees_the_hotkey(
        self, make_controller, monkeypatch
    ):
        controller = self._controller(make_controller)
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)

        class Backend:
            stops_off_thread = False

            def take_warning(self):
                return None

            def stop(self):
                pass

        def broken_landing(*_args, **_kwargs):
            raise ValueError("the player would not open")

        monkeypatch.setattr(controller.recording.lander, "land", broken_landing)
        controller.recording.state.active = ActiveRecording(Backend(), "/tmp/rec.mp4", "open")

        controller.recording.stop()

        assert controller.recording.state.active is None
        assert controller.recording.state.stopping is False
        assert any("the player would not open" in line for line in said)


class TestTheChoosersOutcomeWins:
    """What the user picked on the chooser a moment ago beats a setting
    they configured once.
    """

    def _controller(self, make_controller, monkeypatch, stored_review: bool):
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture",
            lambda cd=None: "review" if stored_review else "clip",
        )
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 400, 300)],
        )
        controller.start_capture()
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))
        return controller

    def test_review_opens_a_window_even_when_the_setting_says_otherwise(
        self, make_controller, monkeypatch
    ):
        controller = self._controller(make_controller, monkeypatch, stored_review=False)
        controller.overlay.window._chooser.set_after("review")

        controller.overlay.window.copy()

        assert len(controller.editors.reviews) == 1

    @pytest.mark.parametrize("outcome", ["clip", "file"])
    def test_the_other_outcomes_open_nothing(
        self, make_controller, monkeypatch, outcome
    ):
        controller = self._controller(make_controller, monkeypatch, stored_review=True)
        controller.overlay.window._chooser.set_after(outcome)

        controller.overlay.window.copy()

        assert controller.editors.reviews == []

    def test_an_untouched_chooser_carries_what_settings_said(
        self, make_controller, monkeypatch
    ):
        # It is seeded from Settings when the overlay opens, so "untouched"
        # and "agrees with Settings" are the same state.
        controller = self._controller(make_controller, monkeypatch, stored_review=True)

        assert controller.overlay.window.outcome == "review"

        controller.overlay.window.copy()

        assert len(controller.editors.reviews) == 1


class _FakeScreen:
    """Stand-in for QScreen exposing only what `_real_monitor_geometries()`
    calls -- `geometry()` -- mirroring test_capture.py's `_FakeScreen` for
    the same reason: a monitor above-and-left of the primary, or two
    monitors at different scale factors, isn't reachable on the single real
    display this suite normally runs under, so both are faked here instead.
    """

    def __init__(self, geometry: QRect):
        self._geometry = geometry

    def geometry(self) -> QRect:
        return self._geometry


class _FakeQGuiApplication:
    """Stand-in for the QGuiApplication class object itself -- see
    test_capture.py's identical pattern. `_real_monitor_geometries()` calls
    `QGuiApplication.screens()` the same class-style way capture.py does,
    so monkeypatching the module's `QGuiApplication` name to an instance of
    this works the same way attribute lookup would on the real class.
    """

    def __init__(self, screens):
        self._screens = screens

    def screens(self):
        return self._screens


class TestRealMonitorGeometries:
    """SNX-89: `_real_monitor_geometries()` is what feeds the overlay's
    per-monitor chrome/veil placement (`AppController.start_capture`) when
    no synthetic list is injected. On Linux this is Qt's own screen list,
    which also works on Windows -- CLAUDE.md's per-monitor-DPI and
    negative-coordinate warnings are about what that list can *contain* on
    Windows, not about needing Windows-specific code to read it, so these
    tests fake `QGuiApplication.screens()` rather than exercise any
    platform-specific path.
    """

    def test_covers_every_screen_including_one_above_and_left(
        self, make_controller, monkeypatch
    ):
        # Mirrors the real three-monitor Windows desktop
        # TestQtNativeWindowsBackend (test_capture.py) was verified
        # against: one screen right of the primary, one above-and-left of
        # it -- negative x *and* negative y in the same virtual desktop.
        screens = [
            _FakeScreen(QRect(0, 0, 2560, 1440)),
            _FakeScreen(QRect(2560, 0, 2560, 1440)),
            _FakeScreen(QRect(1164, -1440, 2560, 1440)),
        ]
        monkeypatch.setattr(screens_module, "QGuiApplication", _FakeQGuiApplication(screens))
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        geometries = controller.snips._screens.geometries()

        assert geometries == [
            QRectF(0, 0, 2560, 1440),
            QRectF(2560, 0, 2560, 1440),
            QRectF(1164, -1440, 2560, 1440),
        ]

    def test_covers_two_monitors_at_different_scale_factors(
        self, make_controller, monkeypatch
    ):
        # Qt already reports each screen's geometry divided by its own
        # devicePixelRatio, so two physically-1920x1080 panels -- one at
        # 100% scale, one at 200% -- come back with different logical
        # sizes even though `_real_monitor_geometries()` is nothing more
        # than a pass-through of Qt's own screen list.
        screens = [
            _FakeScreen(QRect(0, 0, 1920, 1080)),  # 100% scale
            _FakeScreen(QRect(1920, 0, 960, 540)),  # 200% scale, same panel size
        ]
        monkeypatch.setattr(screens_module, "QGuiApplication", _FakeQGuiApplication(screens))
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        geometries = controller.snips._screens.geometries()

        assert geometries == [QRectF(0, 0, 1920, 1080), QRectF(1920, 0, 960, 540)]


def make_scaled_capture_frame(
    logical_origin: QPointF, logical_size: QSizeF, ratio: float, fill_color=FILL_COLOR
) -> Frame:
    """A synthetic `Frame` whose image carries more pixels than its logical
    size, the same way a real capture does on any display with a device
    pixel ratio above one -- see `Frame`'s own docstring. Used below to
    prove the overlay's selection/export/chrome-placement math is correct
    against a scaled, negative-origin frame without needing real HiDPI or
    multi-monitor Windows hardware to reach it.
    """
    image = QImage(
        round(logical_size.width() * ratio),
        round(logical_size.height() * ratio),
        QImage.Format.Format_RGB32,
    )
    image.fill(fill_color)
    return Frame(image=image, logical_origin=logical_origin, logical_size=logical_size)


class TestWindowsShapedMultiMonitorSelection:
    """SNX-89: the overlay covers a Windows-shaped multi-monitor desktop --
    a monitor above-and-left of the primary (negative logical coordinates)
    and neighbouring monitors at different scale factors -- correctly, and
    none of this needs real Windows hardware to prove: a synthetic scaled
    `Frame` plus injected `monitor_geometries` exercises exactly the same
    code `start_capture()` wires a real capture through.
    """

    @pytest.fixture(autouse=True)
    def _windows_uses_one_virtual_desktop_surface(self, monkeypatch):
        monkeypatch.setattr(snip_flow, "detect_session_type", lambda: "x11")

    def test_selection_on_a_negative_origin_monitor_does_not_drift(self, make_controller):
        # Same three-monitor layout as TestRealMonitorGeometries above and
        # TestQtNativeWindowsBackend (test_capture.py): virtual desktop
        # union is QRectF(0, -1440, 5120, 2880). The frame's image carries
        # 2x the logical pixels, the same as a real capture would on a
        # scaled display (Frame's per-axis scale, not a single assumed
        # factor, is what `Frame.crop()`/`render_selection()` already use
        # to map between the two -- see their own docstrings).
        monitor_geometries = [
            QRectF(0, 0, 2560, 1440),
            QRectF(2560, 0, 2560, 1440),
            QRectF(1164, -1440, 2560, 1440),  # above-and-left of the primary
        ]
        frame = make_scaled_capture_frame(QPointF(0, -1440), QSizeF(5120, 2880), ratio=2.0)
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(frame)]),
            FakeTransport(make_transport_state()),
            monitor_geometries=monitor_geometries,
        )
        controller.start_capture()
        overlay = controller.overlay.window

        # A selection entirely on the negative-origin monitor: absolute
        # QRectF(1300, -1200, 400, 300), which in this window's own
        # coordinates (absolute minus the frame's logical origin) is
        # QRect(1300, 240, 400, 300).
        selection = QRect(1300, 240, 400, 300)
        overlay.set_selection(selection)

        # No drift: the selection's own absolute point resolves to the
        # negative-origin monitor, not the primary or its neighbour --
        # this is exactly what `_chrome_bounds()` relies on to keep the
        # floating bar on the monitor the user is actually pointing at.
        absolute_point = overlay._to_absolute(QPointF(selection.center()))
        assert overlay._monitor_at(absolute_point) == QRectF(1164, -1440, 2560, 1440)

        # The dimension chip reports logical size, matching the behaviour
        # already required on Linux -- never the frame's larger pixel size.
        size_text, _mark_text = overlay._dimension_chip_texts()
        assert size_text == "400 × 300"

        # The exported image is at native resolution (2x here), not
        # downscaled to the selection's logical size.
        rendered = overlay.rendered_image()
        assert rendered.width() == 800
        assert rendered.height() == 600

    def test_selections_on_neighbouring_monitors_at_different_scales_stay_on_their_own_monitor(
        self, make_controller
    ):
        # Monitor A: 1920x1080 logical at 100% scale. Monitor B: 960x540
        # logical at 200% scale (same physical panel size, half the
        # logical footprint) -- placed directly beside A, per CLAUDE.md's
        # warning that two displays can carry different scale factors at
        # once. The frame's own image is still one uniform 2x composite
        # (Frame/crop() can only represent one ratio for the whole image --
        # see QtNativeX11Backend's own comment on why per-monitor DPI needs
        # a Frame-level model change that is out of scope here); what this
        # proves is that the *selection* math -- purely logical-coordinate,
        # decoupled from the frame's pixel resolution -- never drifts or
        # bleeds across the boundary between two differently-scaled
        # neighbours.
        monitor_a = QRectF(0, 0, 1920, 1080)
        monitor_b = QRectF(1920, 0, 960, 540)
        frame = make_scaled_capture_frame(QPointF(0, 0), QSizeF(2880, 1080), ratio=2.0)
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(frame)]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[monitor_a, monitor_b],
        )
        controller.start_capture()
        overlay = controller.overlay.window

        # Entirely on A, close to the shared boundary.
        overlay.set_selection(QRect(1800, 100, 100, 100))
        assert overlay._monitor_at(overlay._to_absolute(QPointF(1850, 150))) == monitor_a

        # Entirely on B, close to the same boundary from the other side.
        selection_b = QRect(2000, 50, 300, 200)
        overlay.set_selection(selection_b)
        assert overlay._monitor_at(overlay._to_absolute(QPointF(2150, 150))) == monitor_b

        size_text, _mark_text = overlay._dimension_chip_texts()
        assert size_text == "300 × 200"
        rendered = overlay.rendered_image()
        assert rendered.width() == 600
        assert rendered.height() == 400


class TestTheOutlineIsUpBeforeTheRecorderStarts:
    """Reported as "a weird pause flash from when u drag a recording region
    to actually seeing the recording happening".

    Starting a GNOME screencast is a blocking D-Bus round trip -- measured
    at 340-540ms on a real session -- and the outline used to go up *after*
    it returned. So the overlay came down, the UI thread wedged, and for a
    third of a second the screen carried neither the frozen frame nor any
    sign of a recording. Then everything arrived at once.

    The fix is an ordering, which is what these protect: everything the
    user can see goes up first, and only the clock waits for the backend.
    """

    @staticmethod
    def _controller(make_controller, backend):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
        )

    def test_the_chrome_is_shown_before_the_backend_is_started(
        self, make_controller, monkeypatch
    ):
        order = []

        backend = FakeRecordingBackend()
        original_start = backend.start
        def start(rect, path):
            order.append("backend")
            return original_start(rect, path)
        backend.start = start

        controller = self._controller(make_controller, backend)
        original_chrome = controller.recording.chrome.show
        def chrome(rect):
            order.append("chrome")
            return original_chrome(rect)
        controller.recording.chrome.show = chrome

        _record(controller, QRectF(50, 50, 200, 150))

        assert order == ["chrome", "backend"]

    def test_the_pill_says_starting_rather_than_claiming_a_clock(
        self, make_controller
    ):
        # GNOME takes ~460ms to build its capture pipeline. A pill reading
        # "0:00" through that claims the recording has begun, so anyone who
        # starts performing on it loses the opening half second.
        seen = {}

        backend = FakeRecordingBackend()
        controller = self._controller(make_controller, backend)
        original = backend.start
        def start(rect, path):
            hud = controller.recording.bar.widget
            seen["label"] = hud.clock_text() if hud is not None else None
            return original(rect, path)
        backend.start = start

        _record(controller, QRectF(50, 50, 200, 150))

        assert seen["label"] == _STARTING_LABEL
        # And once it really is recording, the clock is a clock again.
        assert controller.recording.bar.widget.clock_text() != _STARTING_LABEL

    def test_the_clock_starts_after_the_backend_not_before(
        self, make_controller
    ):
        # The other half of the same ordering: moving the *visible* work
        # earlier must not drag the elapsed time with it, or every
        # recording would report the backend's start-up as footage.
        seen = {}

        backend = FakeRecordingBackend()
        controller = self._controller(make_controller, backend)
        original = backend.start
        def start(rect, path):
            seen["clock_at_start"] = controller.recording.live.clock._started_at
            return original(rect, path)
        backend.start = start

        controller.recording.live.clock._started_at = None
        _record(controller, QRectF(50, 50, 200, 150))

        assert seen["clock_at_start"] is None
        assert controller.recording.live.clock._started_at is not None

    def test_a_failed_start_leaves_no_outline_behind(
        self, make_controller
    ):
        # The chrome is up before we know the recording will happen, so the
        # failure path has to take it down again -- otherwise a backend
        # that refuses leaves a red rectangle on screen around nothing.
        # A plain exception, which is what a backend actually raises -- the
        # registry catches `Exception` and wraps the lot.
        backend = FakeRecordingBackend(start_error=RuntimeError("no recorder here"))
        controller = self._controller(make_controller, backend)

        _record(controller, QRectF(50, 50, 200, 150))

        assert controller.recording.state.active is None
        assert controller.recording.chrome.region_frame.is_exposed() is False


class TestRegionFrameExposure:
    def test_an_empty_frame_is_not_exposed(self):
        # Nothing shown is not everything shown -- an `all()` over an empty
        # list is True, which would have reported a frame that had never
        # been shown as being on screen.
        from snipux.flowbars import RegionFrame

        assert RegionFrame().is_exposed() is False

    def test_a_prepared_frame_is_transparent_until_revealed(self):
        from snipux.flowbars import RegionFrame

        frame = RegionFrame()
        frame.prepare_around(QRectF(10, 20, 100, 80))

        assert all(edge._colour.alpha() == 0 for edge in frame.widgets())

        frame.reveal()

        assert all(edge._colour.alpha() > 0 for edge in frame.widgets())

    def test_the_single_window_paints_only_outside_the_recorded_area(self):
        from snipux.flowbars import RegionFrame

        frame = RegionFrame(thickness=3)
        frame.prepare_around(QRectF(10, 20, 100, 80), single_window=True)
        frame.reveal()
        image = frame.widgets()[0].grab().toImage()

        assert image.pixelColor(1, 1).alpha() > 0
        assert image.pixelColor(
            image.width() // 2, image.height() // 2
        ).alpha() == 0
        assert frame.widgets()[0].mask().contains(QPoint(1, 1))
        assert not frame.widgets()[0].mask().contains(
            QPoint(image.width() // 2, image.height() // 2)
        )


class TestRecordingErrorAcceptsAPlainMessage:
    def test_a_string_is_treated_as_the_message_not_as_failures(self):
        # `RecordingError("the display is locked")` is what a backend author
        # will write. Iterating that string as (name, exception) pairs made
        # the exception constructor itself raise ValueError.
        from snipux.recording import RecordingError

        error = RecordingError("the display is locked")

        assert str(error) == "the display is locked"
        assert error.failures == []
        assert error.unavailable == []

    def test_the_pair_form_still_summarises_every_backend(self):
        from snipux.recording import RecordingError

        error = RecordingError([("gnome", RuntimeError("bus is gone")),
                                ("x11", RuntimeError("no display"))])

        assert "gnome: bus is gone" in str(error)
        assert "x11: no display" in str(error)


class TestTheInterfaceStaysAliveWhileTheRecorderStarts:
    """`ScreencastArea` takes ~500ms to answer -- measured, and reproduced
    with `gdbus`, so it is GNOME building its capture pipeline rather than
    anything snipux does. Called on the UI thread it froze the window for
    that whole time, reported as the app feeling stuck between pressing
    Record and recording.

    It does not start any sooner now. Nothing can. These cover the part
    that was fixable: the interface not dying while it happens, and the
    controls that became reachable as a result behaving.
    """

    @staticmethod
    def _slow_backend(delay=0.25):
        backend = FakeRecordingBackend()
        # Opted in, as GnomeScreencastBackend is: these tests are about the
        # off-thread path, and a backend that has not said it is safe there
        # correctly does not take it.
        backend.starts_off_thread = True
        original = backend.start
        def start(rect, path):
            time.sleep(delay)
            return original(rect, path)
        backend.start = start
        return backend

    def _controller(self, make_controller, backend):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
        )

    def test_the_event_loop_keeps_running_during_the_start(self, make_controller):
        # The whole point. A frozen loop fires no timers at all.
        controller = self._controller(make_controller, self._slow_backend())
        ticks = []
        heartbeat = QTimer()
        heartbeat.setInterval(10)
        heartbeat.timeout.connect(lambda: ticks.append(1))
        heartbeat.start()

        _record(controller, QRectF(50, 50, 200, 150))
        heartbeat.stop()

        assert ticks, "the UI thread was blocked for the whole start"

    def test_the_recording_is_running_by_the_time_the_call_returns(
        self, make_controller
    ):
        # The nested loop exists so callers -- and every existing test --
        # keep seeing a synchronous start.
        controller = self._controller(make_controller, self._slow_backend())

        _record(controller, QRectF(50, 50, 200, 150))

        assert controller.recording.state.active is not None
        assert controller.recording.state.starting is False

    def test_stop_during_start_up_is_recorded_rather_than_ignored(
        self, make_controller
    ):
        # Deterministic half: with a start in flight there is nothing to
        # stop yet, so the press must be remembered instead of hitting the
        # "no active recording" guard and vanishing.
        backend = FakeRecordingBackend()
        controller = self._controller(make_controller, backend)
        controller.recording.state.starting = True

        controller.recording.stop()

        assert controller.recording.state.pending_request == "stop"
        assert not backend.stop_calls

    def test_discard_during_start_up_is_recorded_as_a_discard(
        self, make_controller
    ):
        # The two mean different things once the file exists, so the
        # request has to remember which was asked for.
        controller = self._controller(make_controller, FakeRecordingBackend())
        controller.recording.state.starting = True

        controller.recording.discard()

        assert controller.recording.state.pending_request == "discard"

    def test_the_shortcut_during_start_up_means_stop_not_a_new_snip(
        self, make_controller
    ):
        # `start_capture` means "stop" while a recording runs; a recording
        # a few hundred milliseconds from running is the same answer, not
        # an invitation to overlay it.
        controller = self._controller(make_controller, FakeRecordingBackend())
        controller.recording.state.starting = True

        controller.start_capture()

        assert controller.overlay.window is None
        assert controller.recording.state.pending_request == "stop"

    def test_a_stop_asked_for_mid_start_really_stops_the_recording(
        self, make_controller
    ):
        # End to end through the nested loop: pressed 150ms into a 400ms
        # start, comfortably clear of the repaint pump that runs before it.
        backend = self._slow_backend(delay=0.4)
        controller = self._controller(make_controller, backend)
        QTimer.singleShot(150, controller.recording.stop)

        _record(controller, QRectF(50, 50, 200, 150))

        assert controller.recording.state.active is None
        assert backend.stop_calls, "the backend was never stopped"
        assert controller.recording.state.pending_request is None

    def test_a_backend_that_has_not_opted_in_starts_on_the_ui_thread(
        self, make_controller
    ):
        # The Windows recorder builds a QScreenCapture, a
        # QMediaCaptureSession and a QMediaRecorder in start(). Created on
        # a worker thread they refuse everything stop() later asks of them,
        # and it has no measured need for this anyway -- the delay being
        # fixed is GNOME's D-Bus round trip.
        threads = []

        backend = FakeRecordingBackend()
        assert backend.starts_off_thread is False, "the default must be off"
        original = backend.start
        def start(rect, path):
            threads.append(threading.current_thread())
            return original(rect, path)
        backend.start = start

        controller = self._controller(make_controller, backend)
        _record(controller, QRectF(50, 50, 200, 150))

        assert threads == [threading.main_thread()]

    def test_an_opted_in_backend_really_does_start_off_the_ui_thread(
        self, make_controller
    ):
        threads = []

        backend = FakeRecordingBackend()
        backend.starts_off_thread = True
        original = backend.start
        def start(rect, path):
            threads.append(threading.current_thread())
            return original(rect, path)
        backend.start = start

        controller = self._controller(make_controller, backend)
        _record(controller, QRectF(50, 50, 200, 150))

        assert threads and threads[0] is not threading.main_thread()

    def test_the_recorder_is_handed_the_frame_rate_and_cursor_from_settings(
        self, make_controller, monkeypatch
    ):
        # Read by the controller at each start, so a change in Settings
        # takes effect on the next recording, and handed to the recorder
        # rather than left for it to look up.
        monkeypatch.setattr(setup_desktop, "load_recording_frame_rate", lambda: 15)
        monkeypatch.setattr(setup_desktop, "load_recording_draw_cursor", lambda: False)
        backend = FakeRecordingBackend()
        controller = self._controller(make_controller, backend)

        _record(controller, QRectF(50, 50, 200, 150))

        assert backend.options.frame_rate == 15
        assert backend.options.draw_cursor is False

    def test_a_failed_start_still_raises_through_the_nested_loop(
        self, make_controller
    ):
        # The worker catches the exception and hands it back; it must be
        # re-raised on the UI thread rather than swallowed into a silent
        # non-recording.
        backend = FakeRecordingBackend(start_error=RuntimeError("no recorder"))
        controller = self._controller(make_controller, backend)

        _record(controller, QRectF(50, 50, 200, 150))

        assert controller.recording.state.active is None
        assert controller.recording.state.starting is False


class _HeldStopBackend(FakeRecordingBackend):
    """A recorder whose `stop()` does not return until the test lets it,
    which is what makes "while the stop is in flight" a moment a test can
    stand in rather than a sleep it hopes to land inside.
    """

    stops_off_thread = True

    # Only reached when the code under test is wrong (the stop ran on the
    # UI thread, so nothing could release it). Bounded so that fails
    # rather than hangs.
    _GIVE_UP_AFTER_S = 5

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.entered = threading.Event()
        self.release = threading.Event()
        self.stop_threads = []
        self.finished = False

    def stop(self):
        self.stop_threads.append(threading.current_thread())
        self.entered.set()
        if not self.release.wait(self._GIVE_UP_AFTER_S):
            raise RuntimeError("the test never released the stop")
        try:
            super().stop()
        finally:
            self.finished = True


class TestTheInterfaceStaysAliveWhileTheRecorderStops:
    """GNOME's `stop()` joins a paused recording's pieces and muxes its
    sound with ffmpeg before it returns, and gpu-screen-recorder's waits
    for the recorder to close its file. Called on the UI thread, the bar
    read "Saving…" over an app that answered nothing until it was done.

    The stop is no quicker now. These cover the interface staying alive
    while it runs, and everything that became reachable as a result --
    a second Stop, the shortcut, Discard, Pause, Quit -- leaving the file
    being saved alone.
    """

    @pytest.fixture(autouse=True)
    def _a_tray(self, monkeypatch):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )

    @pytest.fixture(autouse=True)
    def _a_recording_temp_folder_of_its_own(self, monkeypatch, tmp_path):
        # These tests look at the temp file while a stop is in flight. The
        # real folder is shared with every other snipux on the machine,
        # and each one empties it when it starts -- another test run
        # included.
        folder = tmp_path / "recording-temp"
        folder.mkdir()
        monkeypatch.setattr(takes, "recording_temp_dir", lambda: folder)

    def _recording(self, make_controller, monkeypatch, backend, after="save"):
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(50, 50, 200, 150), "No delay", after)
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)
        return controller, said

    @staticmethod
    def _stop_and_meanwhile(controller, backend, act):
        """Press Stop, run `act` on the UI thread once the backend's stop
        is genuinely in flight on its worker, then let the stop finish."""
        def meanwhile():
            assert backend.entered.wait(backend._GIVE_UP_AFTER_S)
            try:
                act()
            finally:
                backend.release.set()

        QTimer.singleShot(0, meanwhile)
        controller.recording.stop()

    def test_an_opted_in_backend_stops_off_the_ui_thread(
        self, make_controller, monkeypatch
    ):
        backend = _HeldStopBackend()
        controller, _said = self._recording(make_controller, monkeypatch, backend)

        self._stop_and_meanwhile(controller, backend, lambda: None)

        assert backend.stop_threads
        assert backend.stop_threads[0] is not threading.main_thread()

    def test_a_backend_that_has_not_opted_in_stops_on_the_ui_thread(
        self, make_controller, monkeypatch
    ):
        # The Windows recorder is QObjects that belong to the UI thread,
        # and its stop was measured at 22-49ms: nothing to fix, and a
        # worker thread would break it.
        threads = []
        backend = FakeRecordingBackend()
        assert backend.stops_off_thread is False, "the default must be off"
        original = backend.stop
        def stop():
            threads.append(threading.current_thread())
            return original()
        backend.stop = stop
        controller, _said = self._recording(make_controller, monkeypatch, backend)

        controller.recording.stop()

        assert threads == [threading.main_thread()]

    def test_the_event_loop_keeps_running_during_the_stop(
        self, make_controller, monkeypatch
    ):
        # A frozen loop fires no timers, so a stop only a timer can release
        # never would be.
        backend = _HeldStopBackend()
        controller, _said = self._recording(make_controller, monkeypatch, backend)
        ticks = []
        heartbeat = QTimer()
        heartbeat.setInterval(10)
        def tick():
            ticks.append(1)
            backend.release.set()
        heartbeat.timeout.connect(tick)
        heartbeat.start()

        controller.recording.stop()
        heartbeat.stop()

        assert ticks, "the UI thread was blocked for the whole stop"
        assert backend.stop_calls == [True]

    def test_the_bar_reads_saving_and_the_file_stays_put_until_the_stop_returns(
        self, make_controller, monkeypatch, tmp_path
    ):
        backend = _HeldStopBackend()
        controller, _said = self._recording(make_controller, monkeypatch, backend)
        _rect, temp_path = backend.start_calls[0]
        seen = {}
        def look():
            seen["temp file still there"] = Path(temp_path).exists()
            seen["landed"] = list(tmp_path.glob("*.mp4"))
            seen["still the active recording"] = controller.recording.state.active is not None
            seen["bar"] = controller.recording.bar.widget.state()

        self._stop_and_meanwhile(controller, backend, look)

        assert seen == {
            "temp file still there": True,
            "landed": [],
            "still the active recording": True,
            "bar": RecordingBar.SAVING,
        }
        assert len(list(tmp_path.glob("*.mp4"))) == 1
        assert not Path(temp_path).exists()
        assert controller.recording.state.active is None
        assert controller.recording.state.stopping is False

    def test_a_second_stop_during_the_stop_does_not_stop_it_twice(
        self, make_controller, monkeypatch, tmp_path
    ):
        backend = _HeldStopBackend()
        controller, said = self._recording(make_controller, monkeypatch, backend)

        self._stop_and_meanwhile(controller, backend, controller.recording.stop)

        assert backend.stop_calls == [True]
        assert len(list(tmp_path.glob("*.mp4"))) == 1
        assert len([line for line in said if "saved to" in line]) == 1

    def test_the_shortcut_during_the_stop_neither_stops_again_nor_opens_a_snip(
        self, make_controller, monkeypatch
    ):
        backend = _HeldStopBackend()
        controller, _said = self._recording(make_controller, monkeypatch, backend)

        self._stop_and_meanwhile(controller, backend, controller.start_capture)

        assert controller.overlay.window is None
        assert backend.stop_calls == [True]

    def test_discard_during_the_stop_leaves_the_recording_to_be_saved(
        self, make_controller, monkeypatch, tmp_path
    ):
        # The user pressed Stop first, and the recording is already being
        # written out. The bar that follows offers Discard for the file.
        backend = _HeldStopBackend()
        controller, said = self._recording(make_controller, monkeypatch, backend)

        self._stop_and_meanwhile(controller, backend, controller.recording.on_discard_clicked)

        assert len(list(tmp_path.glob("*.mp4"))) == 1
        assert "Recording discarded." not in said
        assert backend.stop_calls == [True]

    def test_pause_during_the_stop_does_not_reach_the_backend(
        self, make_controller, monkeypatch
    ):
        # The worker thread owns the backend until it reports back.
        backend = _HeldStopBackend(can_pause=True)
        controller, _said = self._recording(make_controller, monkeypatch, backend)

        self._stop_and_meanwhile(controller, backend, controller.recording.live.toggle_pause)

        assert backend.pause_calls == []

    def test_a_stop_that_fails_off_the_ui_thread_is_reported_and_lands_nothing(
        self, make_controller, monkeypatch, tmp_path
    ):
        backend = _HeldStopBackend(
            stop_error=RuntimeError("did not stop cleanly; the video may be incomplete")
        )
        controller, said = self._recording(make_controller, monkeypatch, backend)

        self._stop_and_meanwhile(controller, backend, lambda: None)

        assert said == [
            "Stopping the recording failed: "
            "did not stop cleanly; the video may be incomplete"
        ]
        assert list(tmp_path.glob("*.mp4")) == []
        assert controller.recording.state.active is None
        assert controller.recording.state.stopping is False

    def test_pieces_that_could_not_be_joined_off_thread_are_still_kept(
        self, make_controller, monkeypatch, tmp_path
    ):
        piece = tmp_path / "staging" / "take.webm"
        piece.parent.mkdir()
        piece.write_bytes(b"a piece")
        backend = _HeldStopBackend(
            stop_error=RecordingPartsError("could not join", [str(piece)])
        )
        controller, said = self._recording(make_controller, monkeypatch, backend)

        self._stop_and_meanwhile(controller, backend, lambda: None)

        (kept,) = tmp_path.glob("*.webm")
        assert len(said) == 1 and str(kept) in said[0]

    def test_quitting_during_the_stop_waits_for_the_file_before_landing_it(
        self, make_controller, monkeypatch, tmp_path
    ):
        # `QApplication.quit()` comes down to `exit()`, which ends every
        # running event loop -- the one waiting on the worker included. So
        # that loop returning is not the stop returning.
        backend = _HeldStopBackend()
        controller, _said = self._recording(make_controller, monkeypatch, backend)
        finished_when_waited_on = []
        wait = RecorderStopper.wait_until_finished
        def release_then_wait(stopper):
            finished_when_waited_on.append(backend.finished)
            backend.release.set()
            wait(stopper)
        monkeypatch.setattr(
            RecorderStopper, "wait_until_finished", release_then_wait
        )
        def quit_mid_stop():
            assert backend.entered.wait(backend._GIVE_UP_AFTER_S)
            QCoreApplication.exit(0)

        QTimer.singleShot(0, quit_mid_stop)
        controller.recording.stop()

        assert finished_when_waited_on == [False]
        assert backend.finished
        assert len(list(tmp_path.glob("*.mp4"))) == 1


class TestTheUpdateCommand:
    """`snipux --update` exists so nobody has to keep a seventy-character
    URL somewhere they can find it again. It is not a second update
    mechanism -- it runs exactly the command the README documents.
    """

    def _ran(self, monkeypatch, code=0):
        calls = []

        def runner(command):
            calls.append(command)
            return code

        return calls, runner

    def test_it_runs_pip_against_this_interpreter(self, monkeypatch, capsys):
        # Never a bare `pip`: the interpreter running Snipux is by
        # definition the environment Snipux is installed into, and a `pip`
        # on PATH may belong to a different one -- which would report
        # success and upgrade nothing the user is running.
        calls, runner = self._ran(monkeypatch)

        assert run_update(runner=runner) == 0

        assert calls[0][:4] == [sys.executable, "-m", "pip", "install"]

    def test_it_upgrades_rather_than_forcing(self, monkeypatch):
        # Both fetch the newer code; only --upgrade leaves the
        # dependencies alone. Forcing would re-download the whole of Qt on
        # every update.
        calls, runner = self._ran(monkeypatch)

        run_update(runner=runner)

        assert "--upgrade" in calls[0]
        assert "--force-reinstall" not in calls[0]

    def test_it_installs_from_the_documented_url(self, monkeypatch):
        calls, runner = self._ran(monkeypatch)

        run_update(runner=runner)

        assert calls[0][-1] == UPDATE_TARGET
        # The package name, not a URL: pip resolves the newest release from
        # PyPI, and can tell an already-current install from an old one.
        assert UPDATE_TARGET == "snipux"
        assert "://" not in UPDATE_TARGET

    def test_success_says_what_to_restart(self, monkeypatch, capsys):
        _calls, runner = self._ran(monkeypatch)

        run_update(runner=runner)

        assert "Quit Snipux" in capsys.readouterr().out

    def test_a_failing_pip_is_reported_not_claimed_as_success(
        self, monkeypatch, capsys
    ):
        _calls, runner = self._ran(monkeypatch, code=2)

        assert run_update(runner=runner) == 2
        assert "Update failed" in capsys.readouterr().out

    def test_no_pip_at_all_is_a_note_not_a_traceback(self, capsys):
        def boom(_command):
            raise OSError("pip is not installed")

        assert run_update(runner=boom) == 1
        assert "Could not run pip" in capsys.readouterr().out

    def test_a_frozen_build_refuses_and_says_why(self, monkeypatch, capsys):
        # `sys.executable` is snipux.exe in a PyInstaller build, so `-m pip`
        # would fail there with something unreadable. A frozen build is
        # replaced by downloading a new one.
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        calls, runner = self._ran(monkeypatch)

        assert run_update(runner=runner) == 1
        assert calls == [], "pip must not be run in a frozen build"
        assert "standalone build" in capsys.readouterr().out

    def test_an_appimage_is_told_to_download_an_appimage(self, monkeypatch, capsys):
        # There are three standalone builds now and each is replaced
        # differently. $APPIMAGE is AppRun's own marker, the same one
        # find_console_script() reads, and a Linux user sent after
        # snipux.exe has been told to do something impossible.
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setenv("APPIMAGE", "/home/someone/Snipux-1.0.0-x86_64.AppImage")
        calls, runner = self._ran(monkeypatch)

        assert run_update(runner=runner) == 1
        assert calls == []
        out = capsys.readouterr().out
        assert "AppImage" in out
        assert "snipux.exe" not in out

    def test_a_frozen_linux_build_is_told_about_the_deb(self, monkeypatch, capsys):
        # Frozen on Linux with no $APPIMAGE is the .deb -- the one route
        # that has a package manager to hand the new file to.
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.delenv("APPIMAGE", raising=False)
        calls, runner = self._ran(monkeypatch)

        assert run_update(runner=runner) == 1
        assert calls == []
        out = capsys.readouterr().out
        assert ".deb" in out
        assert "snipux.exe" not in out

    def test_a_frozen_windows_build_is_still_told_about_the_exe(self, monkeypatch, capsys):
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.delenv("APPIMAGE", raising=False)
        calls, runner = self._ran(monkeypatch)

        assert run_update(runner=runner) == 1
        assert calls == []
        assert "snipux.exe" in capsys.readouterr().out


class TestTheUpdateCommandFromAnAppImage:
    """`snipux --update` from an AppImage that can replace itself does what
    the tray's Update item does. The platform, both requests and the
    download folder are fakes: no network, no AppImage.
    """

    ASSET = "Snipux-99.0.0-x86_64.AppImage"
    URL = "https://example/Snipux-99.0.0-x86_64.AppImage"
    BODY = b"the published AppImage"

    @pytest.fixture
    def appimage(self, monkeypatch):
        """A platform that says this is a replaceable AppImage, recording
        what it is asked to install."""
        installed = []
        monkeypatch.setattr(platform, "is_linux", lambda: True)
        monkeypatch.setattr(
            platform.current, "update_asset_name",
            lambda version: f"Snipux-{version}-x86_64.AppImage",
        )
        monkeypatch.setattr(
            platform.current, "install_update",
            lambda path: installed.append(Path(path).read_bytes()) or True,
        )
        monkeypatch.setattr(
            platform.current, "manual_update_hint", lambda version: "Do it by hand."
        )
        return installed

    def _opener(self, *, version="99.0.0", body=None, digest=None, assets=True):
        import hashlib

        body = self.BODY if body is None else body
        if digest is None:
            digest = "sha256:" + hashlib.sha256(self.BODY).hexdigest()
        release = {"tag_name": f"v{version}", "assets": []}
        if assets:
            release["assets"].append(
                {"name": self.ASSET, "browser_download_url": self.URL, "digest": digest}
            )
        asked = []

        def opener(url):
            asked.append(url)
            if url == updates.LATEST_RELEASE_URL:
                return json.dumps(release).encode()
            return body

        return opener, asked

    def test_it_downloads_checks_and_installs(self, appimage, tmp_path, capsys):
        opener, asked = self._opener()

        assert run_update(opener=opener, temp_dir=tmp_path) == 0

        assert asked == [updates.LATEST_RELEASE_URL, self.URL]
        assert appimage == [self.BODY]
        out = capsys.readouterr().out
        assert "Updated to Snipux 99.0.0" in out
        # It replaced a file; the snipux in the tray is still the old one.
        assert "Quit Snipux from the tray" in out

    def test_pip_is_never_run(self, appimage, tmp_path):
        opener, _asked = self._opener()
        ran = []

        run_update(runner=lambda c: ran.append(c) or 0, opener=opener, temp_dir=tmp_path)

        assert ran == []

    def test_a_file_that_is_not_the_published_one_is_not_installed(
        self, appimage, tmp_path, capsys
    ):
        opener, _asked = self._opener(body=b"something else entirely")

        assert run_update(opener=opener, temp_dir=tmp_path) == 1

        assert appimage == []
        assert "not the file Snipux published" in capsys.readouterr().out
        # Never written anywhere, not even to the download folder.
        assert list(tmp_path.rglob("*.AppImage*")) == []

    def test_a_release_with_no_digest_is_not_downloaded(self, appimage, tmp_path, capsys):
        opener, asked = self._opener(digest="")

        assert run_update(opener=opener, temp_dir=tmp_path) == 1

        assert asked == [updates.LATEST_RELEASE_URL]
        assert appimage == []
        assert "cannot be verified" in capsys.readouterr().out

    def test_offline_says_so(self, appimage, tmp_path, capsys):
        def offline(url):
            raise OSError("Network is unreachable")

        assert run_update(opener=offline, temp_dir=tmp_path) == 1

        assert appimage == []
        assert "Try again when you are online" in capsys.readouterr().out

    def test_a_download_that_fails_says_so(self, appimage, tmp_path, capsys):
        opener, _asked = self._opener()

        def cut_off(url):
            if url == updates.LATEST_RELEASE_URL:
                return opener(url)
            raise OSError("Connection reset by peer")

        assert run_update(opener=cut_off, temp_dir=tmp_path) == 1

        assert appimage == []
        assert "Could not download the update" in capsys.readouterr().out

    def test_already_newest_downloads_nothing(self, appimage, tmp_path, capsys):
        opener, asked = self._opener(version=__version__)

        assert run_update(opener=opener, temp_dir=tmp_path) == 0

        assert asked == [updates.LATEST_RELEASE_URL]
        assert "is the newest version" in capsys.readouterr().out

    def test_a_release_without_this_machines_appimage_says_how_instead(
        self, appimage, tmp_path, capsys
    ):
        opener, asked = self._opener(assets=False)

        assert run_update(opener=opener, temp_dir=tmp_path) == 1

        assert asked == [updates.LATEST_RELEASE_URL]
        out = capsys.readouterr().out
        assert "no AppImage for this machine" in out and "Do it by hand." in out

    def test_a_disk_that_refuses_is_reported_in_the_platforms_words(
        self, appimage, monkeypatch, tmp_path, capsys
    ):
        opener, _asked = self._opener()

        def full(path):
            raise platform.UpdateError("Not enough free space. Free some.")

        monkeypatch.setattr(platform.current, "install_update", full)

        assert run_update(opener=opener, temp_dir=tmp_path) == 1
        assert "Not enough free space. Free some." in capsys.readouterr().out

    def test_the_flag_reaches_it(self, monkeypatch):
        seen = []
        monkeypatch.setattr(commands, "run_update", lambda: seen.append(1) or 0)

        assert main(["--update"]) == 0

        assert seen == [1]

    def test_it_is_exclusive_with_the_other_actions(self, capsys):
        # Every action is mutually exclusive; --update joining them must
        # not quietly become the exception.
        with pytest.raises(SystemExit):
            main(["--update", "--setup"])


class TestAFailedStartAlwaysClearsTheChrome:
    """The red outline and the "Starting" pill go up *before* the backend is
    asked to record, because starting one is a blocking round trip and the
    screen was otherwise blank for a third of a second.

    Only `RecordingError` was caught around that call, so anything else
    escaping left the outline and the pill on screen for the rest of the
    session, over a recording that was not running, with no way to dismiss
    either. `_RecorderStarter.run` catches bare `Exception` and re-raises
    whatever it caught, so "anything else" is reachable.
    """

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 400, 300)],
        )

    def _fail_with(self, controller, monkeypatch, error):
        def boom(_rect, _path):
            raise error

        monkeypatch.setattr(controller.recording.starting, "_start_backend", boom)
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)
        return said

    def test_an_unexpected_error_still_takes_the_outline_down(
        self, make_controller, monkeypatch
    ):
        controller = self._controller(make_controller)
        said = self._fail_with(controller, monkeypatch, RuntimeError("the encoder died"))

        controller.recording.request(QRectF(10, 20, 120, 90), "No delay")
        controller.recording.start_armed()

        assert not controller.recording.chrome.region_frame.is_exposed(), "the red outline was left up"
        assert controller.recording.bar.widget is None, "the Starting pill was left up"
        assert said and "the encoder died" in said[0]

    def test_a_recording_error_still_reads_as_its_own_message(
        self, make_controller, monkeypatch
    ):
        controller = self._controller(make_controller)
        said = self._fail_with(
            controller, monkeypatch, RecordingError("the display is locked")
        )

        controller.recording.request(QRectF(10, 20, 120, 90), "No delay")
        controller.recording.start_armed()

        # A RecordingError is already a sentence written for the user, so it
        # is reported as-is rather than wrapped in "Could not start".
        assert said == ["the display is locked"]


class TestCheckingForUpdates:
    """Nothing checks on a timer or at startup -- this only ever runs
    because someone picked it from the tray. Before it existed there was no
    way to learn a release had happened short of visiting the repository,
    which is how everyone on 1.0.0 would have stayed there.
    """

    def _controller(self, make_controller, monkeypatch):
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)
        return controller, said

    def _answer(self, controller, said, latest):
        """Drive the reply the worker thread would deliver, without one.

        `latest` is a version string for brevity; the handler takes the
        whole release, because what it does next depends on which file that
        release carries for this build.
        """
        release = updates.Release(version=latest) if latest is not None else None
        controller.update_checker.on_checked(release)
        return said[-1]

    def test_a_newer_version_says_how_to_get_it(self, make_controller, monkeypatch):
        controller, said = self._controller(make_controller, monkeypatch)

        message = self._answer(controller, said, "99.0.0")

        assert "99.0.0" in message
        assert "--update" in message

    def test_a_frozen_build_is_sent_to_the_releases_page(self, make_controller, monkeypatch):
        # pip cannot upgrade an exe, an AppImage or a .deb, so telling that
        # user to run `snipux --update` would be useless -- the same split
        # run_update already makes.
        controller, said = self._controller(make_controller, monkeypatch)
        monkeypatch.setattr(sys, "frozen", True, raising=False)

        message = self._answer(controller, said, "99.0.0")

        assert "Releases" in message
        assert "--update" not in message

    def test_being_up_to_date_says_so(self, make_controller, monkeypatch):
        controller, said = self._controller(make_controller, monkeypatch)

        message = self._answer(controller, said, __version__)

        assert __version__ in message
        assert "newest" in message

    def test_an_older_release_is_not_reported_as_an_update(self, make_controller, monkeypatch):
        controller, said = self._controller(make_controller, monkeypatch)

        message = self._answer(controller, said, "0.0.1")

        assert "newest" in message

    def test_a_check_that_could_not_run_says_that_instead(self, make_controller, monkeypatch):
        controller, said = self._controller(make_controller, monkeypatch)

        message = self._answer(controller, said, None)

        assert "Could not check" in message

    def test_a_real_check_reaches_the_tray(self, make_controller, monkeypatch):
        """The real worker, not a fake one: up to 1.2.1 the worker sent a
        version string while the handler read `.version` off it, so every
        check that reached GitHub died silently after "Checking for
        updates...". Each half passed its own tests."""
        from PyQt6.QtCore import QCoreApplication, QEventLoop

        controller, said = self._controller(make_controller, monkeypatch)
        payload = json.dumps({"tag_name": f"v{__version__}", "assets": []}).encode()

        controller.update_checker.check(opener=lambda _url: payload)
        # A deadline and not a count: a busy machine can go through any
        # number of turns before it gives the worker its first.
        deadline = time.monotonic() + 10
        while len(said) < 2 and time.monotonic() < deadline:
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 10)
            time.sleep(0.005)

        assert said[0].startswith("Checking")
        assert len(said) == 2 and "newest" in said[1]

    def test_the_tray_item_is_wired_to_it(self, make_controller, monkeypatch):
        controller, _said = self._controller(make_controller, monkeypatch)
        action = getattr(controller.menu, "update_action", None)
        if action is None:
            # No system tray on this machine, so there is no menu at all --
            # the same condition every other tray test here skips on.
            pytest.skip("no system tray, so no menu to click")
        # The menu connected the bound method when it was built, so
        # replacing the attribute now would not intercept it -- what proves
        # the wiring is that triggering the action gets as far as saying it
        # is checking.
        started = []

        class FakeCheck:
            class finished:
                @staticmethod
                def connect(_slot):
                    pass

            def __init__(self, opener=None):
                started.append(opener)

            def start(self):
                pass

        monkeypatch.setattr(updates, "UpdateCheck", FakeCheck)

        action.trigger()

        assert started, "the tray item did not reach check_for_updates"
        assert _said[0].startswith("Checking")

    def test_the_check_never_reaches_the_network_here(self, make_controller, monkeypatch):
        """The injected opener is the whole point: a test that asked GitHub
        would answer differently on every run and fail without a
        connection."""
        controller, said = self._controller(make_controller, monkeypatch)
        started = []

        class FakeCheck:
            def __init__(self, opener=None):
                started.append(opener)

            finished = None

            def start(self):
                pass

        # The real UpdateCheck starts a thread; what this test is about is
        # that the opener it was handed is the one that would reach the
        # network, never the module's own.
        class _Signal:
            @staticmethod
            def connect(_slot):
                pass

        FakeCheck.finished = _Signal()
        monkeypatch.setattr(updates, "UpdateCheck", FakeCheck)
        sentinel = lambda _url: b"{}"

        controller.update_checker.check(opener=sentinel)

        assert started == [sentinel]
        assert said[0].startswith("Checking")


class TestTheDailyCheck:
    """Once a day, on the launch that becomes resident. A stored date and
    not a timer: snipux is open while it is being used and shut the rest of
    the time, so a timer set for every twenty-four hours would fire
    mid-session or never.
    """

    def _controller(self, make_controller, monkeypatch):
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)
        return controller, said

    def _checked_on(self, monkeypatch, day):
        written = []
        monkeypatch.setattr(setup_desktop, "load_update_checked_on", lambda cd=None: day)
        monkeypatch.setattr(
            setup_desktop, "save_update_checked_on",
            lambda value, cd=None: written.append(value) or True,
        )
        return written

    def _never_reaches_the_network(self, monkeypatch):
        started = []

        class FakeCheck:
            class finished:
                @staticmethod
                def connect(_slot):
                    pass

            def __init__(self, opener=None):
                started.append(opener)

            def start(self):
                pass

        monkeypatch.setattr(updates, "UpdateCheck", FakeCheck)
        # The daily check also tidies up after earlier updates, and a test
        # must not do that to this machine's real temp directory.
        self.tidied = []
        monkeypatch.setattr(
            updates, "remove_old_downloads",
            lambda temp_dir=None: self.tidied.append(temp_dir), raising=False,
        )
        return started

    def test_it_runs_on_the_first_launch_of_a_new_day(self, make_controller, monkeypatch):
        controller, _said = self._controller(make_controller, monkeypatch)
        self._checked_on(monkeypatch, "2020-01-01")
        started = self._never_reaches_the_network(monkeypatch)

        assert controller.update_checker.check_daily() is True
        assert started, "the check never ran"

    def test_the_day_is_only_used_up_by_a_check_that_got_an_answer(
        self, make_controller, monkeypatch
    ):
        # Stamped before asking, a launch with no network skipped the
        # whole day's check without ever making it.
        controller, _said = self._controller(make_controller, monkeypatch)
        written = self._checked_on(monkeypatch, "2020-01-01")
        self._never_reaches_the_network(monkeypatch)

        controller.update_checker.check_daily()
        assert written == []

        controller.update_checker.on_checked(None, quiet=True)
        assert written == []

        controller.update_checker.on_checked(updates.Release(version=__version__), quiet=True)
        assert written == [datetime.date.today().isoformat()]

    def test_it_clears_out_what_earlier_updates_downloaded(self, make_controller, monkeypatch):
        controller, _said = self._controller(make_controller, monkeypatch)
        self._checked_on(monkeypatch, "2020-01-01")
        self._never_reaches_the_network(monkeypatch)

        controller.update_checker.check_daily()

        assert self.tidied == [None]

    def test_a_second_launch_the_same_day_does_not(self, make_controller, monkeypatch):
        controller, _said = self._controller(make_controller, monkeypatch)
        self._checked_on(monkeypatch, datetime.date.today().isoformat())
        started = self._never_reaches_the_network(monkeypatch)

        assert controller.update_checker.check_daily() is False
        assert started == []

    def test_it_says_nothing_when_there_is_nothing_to_say(self, make_controller, monkeypatch):
        # A notification every morning reading "you are up to date" is how a
        # useful notice becomes one people dismiss unread.
        controller, said = self._controller(make_controller, monkeypatch)

        controller.update_checker.on_checked(updates.Release(version=__version__), quiet=True)

        assert said == []

    def test_a_quiet_check_that_fails_stays_quiet(self, make_controller, monkeypatch):
        controller, said = self._controller(make_controller, monkeypatch)

        controller.update_checker.on_checked(None, quiet=True)

        assert said == []

    def test_but_a_new_version_is_always_worth_saying(self, make_controller, monkeypatch):
        controller, said = self._controller(make_controller, monkeypatch)

        controller.update_checker.on_checked(updates.Release(version="99.0.0"), quiet=True)

        assert said and "99.0.0" in said[0]


class TestOneClickUpdate:
    """The tray item is a check until a check has found something, and an
    install after that -- its label says which.
    """

    RELEASE = None  # set per test

    def _controller(self, make_controller, monkeypatch, *, asset=None, url=None):
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)
        monkeypatch.setattr(
            platform.current, "update_asset_name", lambda version: asset
        )
        assets = {asset: url} if asset and url else {}
        release = updates.Release(version="99.0.0", assets=assets)
        return controller, said, release

    def test_a_build_that_can_update_itself_is_offered_the_install(
        self, make_controller, monkeypatch
    ):
        controller, said, release = self._controller(
            make_controller, monkeypatch,
            asset="snipux-setup-99.0.0.exe", url="https://example/setup.exe",
        )

        controller.update_checker.on_checked(release)

        assert "pick Update in the tray menu" in said[0]
        if controller.menu.update_action is not None:
            assert controller.menu.update_action.text() == "Update to 99.0.0"

    def test_a_build_that_cannot_is_told_where_to_go_instead(
        self, make_controller, monkeypatch
    ):
        # A .deb needs root and a pip install has no file on the release at
        # all, so for those the honest answer is the page or `--update`.
        controller, said, release = self._controller(make_controller, monkeypatch)

        controller.update_checker.on_checked(release)

        assert "--update" in said[0] or "Releases page" in said[0]

    def test_the_menu_item_installs_once_something_is_found(
        self, make_controller, monkeypatch
    ):
        controller, _said, release = self._controller(
            make_controller, monkeypatch,
            asset="snipux-setup-99.0.0.exe", url="https://example/setup.exe",
        )
        controller.update_checker.on_checked(release)
        asked = []
        monkeypatch.setattr(
            controller.update_installer, "install_available", lambda: asked.append(1)
        )

        controller.update_installer.on_menu_item()

        assert asked == [1]

    SHA256 = "ab" * 32

    def _downloads(self, monkeypatch):
        """Stands in for the download thread, and records what it was
        asked to fetch and where to."""
        asked = []

        class FakeDownload:
            class finished:
                @staticmethod
                def connect(_slot):
                    pass

            result = None

            def __init__(self, url, destination, opener=None, *, sha256=None):
                asked.append((url, destination, sha256))

            def start(self):
                pass

        monkeypatch.setattr(updates, "Download", FakeDownload)
        return asked

    def test_the_download_is_checked_against_the_published_sha256(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _said, release = self._controller(
            make_controller, monkeypatch,
            asset="snipux-setup-99.0.0.exe", url="https://example/setup.exe",
        )
        release.digests["snipux-setup-99.0.0.exe"] = f"sha256:{self.SHA256}"
        controller.update_checker.available = release
        asked = self._downloads(monkeypatch)

        controller.update_installer.install_available(temp_dir=tmp_path)

        assert [(url, sha256) for url, _destination, sha256 in asked] == [
            ("https://example/setup.exe", self.SHA256)
        ]

    def test_it_downloads_into_a_fresh_folder_not_a_guessable_path(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _said, release = self._controller(
            make_controller, monkeypatch,
            asset="snipux-setup-99.0.0.exe", url="https://example/setup.exe",
        )
        release.digests["snipux-setup-99.0.0.exe"] = f"sha256:{self.SHA256}"
        controller.update_checker.available = release
        asked = self._downloads(monkeypatch)
        left_behind = tmp_path / "snipux-setup-98.0.0.exe"
        left_behind.write_bytes(b"the last update's installer")

        controller.update_installer.install_available(temp_dir=tmp_path)

        destination = asked[0][1]
        assert destination.name == "snipux-setup-99.0.0.exe"
        assert destination.parent != tmp_path
        assert destination.parent.parent == tmp_path
        assert not left_behind.exists()

    def test_a_release_with_no_digest_is_not_downloaded(
        self, make_controller, monkeypatch, tmp_path
    ):
        # It would be run silently, and there is nothing to check it against.
        controller, said, release = self._controller(
            make_controller, monkeypatch,
            asset="snipux-setup-99.0.0.exe", url="https://example/setup.exe",
        )
        controller.update_checker.available = release
        asked = self._downloads(monkeypatch)
        temp_dir = tmp_path / "temp"
        temp_dir.mkdir()

        controller.update_installer.install_available(temp_dir=temp_dir)

        assert asked == []
        assert "cannot be verified" in said[-1] and "Releases page" in said[-1]
        assert list(temp_dir.iterdir()) == []

    def test_a_download_that_is_not_the_published_file_is_not_run(
        self, make_controller, monkeypatch
    ):
        controller, said, _release = self._controller(make_controller, monkeypatch)
        ran = []
        monkeypatch.setattr(
            platform.current, "install_update", lambda path: ran.append(path) or True
        )
        quit_calls = []
        monkeypatch.setattr(controller.update_restart, "_quit", lambda: quit_calls.append(1))

        class Mismatched:
            result = updates.DownloadResult.MISMATCHED

        controller.update_installer._download = Mismatched()
        controller.update_installer.on_downloaded(None)

        assert ran == [] and quit_calls == []
        assert "not the file Snipux published" in said[-1]

    def test_downloading_hands_the_file_to_the_platform(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, said, release = self._controller(
            make_controller, monkeypatch,
            asset="snipux-setup-99.0.0.exe", url="https://example/setup.exe",
        )
        controller.update_checker.available = release
        applied = []
        monkeypatch.setattr(
            platform.current, "install_update",
            lambda path: applied.append(path) or True,
        )
        monkeypatch.setattr(controller.update_restart, "_quit", lambda: None)

        controller.update_installer.on_downloaded(str(tmp_path / "setup.exe"))

        assert applied == [tmp_path / "setup.exe"]

    def test_applying_it_quits_so_the_installer_can_replace_the_exe(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _said, _release = self._controller(make_controller, monkeypatch)
        monkeypatch.setattr(platform.current, "install_update", lambda path: True)
        quit_calls = []
        monkeypatch.setattr(controller.update_restart, "_quit", lambda: quit_calls.append(1))

        controller.update_installer.on_downloaded(str(tmp_path / "setup.exe"))

        assert quit_calls == [1], "an installer cannot write over a running exe"

    def test_a_failed_download_says_so_and_stays_running(
        self, make_controller, monkeypatch
    ):
        controller, said, _release = self._controller(make_controller, monkeypatch)
        quit_calls = []
        monkeypatch.setattr(controller.update_restart, "_quit", lambda: quit_calls.append(1))

        controller.update_installer.on_downloaded(None)

        assert "Could not download" in said[-1]
        assert quit_calls == []

    def test_a_platform_that_refuses_leaves_snipux_alone(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, said, _release = self._controller(make_controller, monkeypatch)
        monkeypatch.setattr(platform.current, "install_update", lambda path: False)
        quit_calls = []
        monkeypatch.setattr(controller.update_restart, "_quit", lambda: quit_calls.append(1))

        controller.update_installer.on_downloaded(str(tmp_path / "setup.exe"))

        assert "Could not start the update" in said[-1]
        assert quit_calls == [], "nothing was replaced, so nothing should close"

    def test_a_platform_that_says_why_is_quoted(
        self, make_controller, monkeypatch, tmp_path
    ):
        # A full disk and a read-only folder need different things done
        # about them, and only the platform knows which this was.
        controller, said, _release = self._controller(make_controller, monkeypatch)

        def full(path):
            raise platform.UpdateError("There is not enough free space. Free some.")

        monkeypatch.setattr(platform.current, "install_update", full)
        quit_calls = []
        monkeypatch.setattr(controller.update_restart, "_quit", lambda: quit_calls.append(1))

        controller.update_installer.on_downloaded(str(tmp_path / "Snipux.AppImage"))

        assert said[-1] == "There is not enough free space. Free some."
        assert quit_calls == []

    def test_a_second_click_does_not_start_a_second_download(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, said, release = self._controller(
            make_controller, monkeypatch,
            asset="Snipux-99.0.0-x86_64.AppImage", url="https://example/a.AppImage",
        )
        controller.update_checker.available = release
        controller.update_installer._download = object()   # one already on its way
        asked = []
        temp_dir = tmp_path / "temp"
        temp_dir.mkdir()

        controller.update_installer.install_available(
            opener=lambda url: asked.append(url) or b"", temp_dir=temp_dir
        )

        assert asked == []
        assert "Still downloading" in said[-1]
        assert list(temp_dir.iterdir()) == []

    def test_a_build_that_cannot_is_told_how_in_its_own_terms(
        self, make_controller, monkeypatch
    ):
        controller, said, release = self._controller(make_controller, monkeypatch)
        monkeypatch.setattr(
            platform.current, "manual_update_hint",
            lambda version: f"Run `pipx upgrade snipux` for {version}.",
        )

        controller.update_checker.on_checked(release)

        assert said[0] == (
            "Snipux 99.0.0 is available. Run `pipx upgrade snipux` for 99.0.0."
        )


class TestRestartingIntoTheUpdate:
    """An AppImage is replaced while it runs, so the last step is this
    process handing over to the new file -- and never two at once.
    """

    def _installed(self, make_controller, monkeypatch, *, relaunched):
        state = make_transport_state()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(state),
        )
        events = []
        monkeypatch.setattr(controller.notices, "say", lambda m: events.append(("said", m)))
        monkeypatch.setattr(controller.update_restart, "_quit", lambda: events.append(("quit",)))
        monkeypatch.setattr(platform.current, "install_update", lambda path: True)
        monkeypatch.setattr(
            controller._transport, "release", lambda: events.append(("released",))
        )

        def relaunch():
            events.append(("relaunched",))
            return relaunched

        monkeypatch.setattr(platform.current, "relaunch_after_update", relaunch)
        controller.update_checker.available = updates.Release(version="99.0.0")
        return controller, events

    def test_it_stops_listening_before_the_new_one_starts(
        self, make_controller, monkeypatch, tmp_path
    ):
        # The other order ends with nothing running: the new snipux finds
        # this one answering, hands it a request and exits, and this one
        # quits a moment later.
        controller, events = self._installed(make_controller, monkeypatch, relaunched=True)

        controller.update_installer.on_downloaded(str(tmp_path / "Snipux.AppImage"))

        assert events == [
            ("released",),
            ("relaunched",),
            ("said", "Updated to Snipux 99.0.0, restarting…"),
            ("quit",),
        ]

    def test_unsaved_settings_kept_open_leave_this_one_listening(
        self, make_controller, monkeypatch, tmp_path
    ):
        # A window that will not close cancels the quit, and the socket is
        # gone by then: nothing could reach this process again.
        controller, events = self._installed(make_controller, monkeypatch, relaunched=True)
        monkeypatch.setattr(
            QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Cancel
        )
        controller.open_settings()
        controller.settings.dialog._mark_dirty()

        controller.update_installer.on_downloaded(str(tmp_path / "Snipux.AppImage"))

        assert [event[0] for event in events] == ["said"]
        assert "Quit Snipux" in events[0][1]
        controller.settings.dialog._dirty = False
        controller.settings.dialog.close()

    def test_an_editor_kept_open_leaves_this_one_listening(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, events = self._installed(make_controller, monkeypatch, relaunched=True)

        class KeptOpen:
            def isVisible(self):
                return True

            def close(self):
                return False

        monkeypatch.setattr(controller.editors, "window", KeptOpen())

        controller.update_restart.restart()
        controller.editors.window = None

        assert [event[0] for event in events] == ["said"]
        assert "Quit Snipux" in events[0][1]

    def test_an_installer_that_restarts_snipux_itself_is_left_to(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, events = self._installed(make_controller, monkeypatch, relaunched=None)

        controller.update_installer.on_downloaded(str(tmp_path / "setup.exe"))

        assert events[-2:] == [("said", "Updating Snipux…"), ("quit",)]

    def test_one_that_will_not_start_leaves_this_one_running_and_listening(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, events = self._installed(make_controller, monkeypatch, relaunched=False)
        reclaimed = []
        monkeypatch.setattr(
            controller._transport, "try_claim", lambda: reclaimed.append("claim") or True
        )
        monkeypatch.setattr(
            controller._transport, "listen", lambda *callbacks: reclaimed.append(callbacks)
        )

        controller.update_installer.on_downloaded(str(tmp_path / "Snipux.AppImage"))

        assert ("quit",) not in events
        assert reclaimed[0] == "claim"
        # Answering the shortcut again, with the same handlers as before.
        assert reclaimed[1] == (
            controller.start_capture, controller.open_settings,
            controller.open_path, controller.open_editor,
            controller.open_history, controller.quit,
        )
        said = events[-1][1]
        assert "99.0.0 is installed" in said and "Quit Snipux" in said
        # The update is done; the menu must not offer to install it again.
        assert controller.update_checker.available is None

    def test_releasing_the_real_socket_lets_the_next_launch_claim_it(self, qapp):
        name = f"snipux-test-release-{os.getpid()}-{id(self)}"
        old = QLocalSocketTransport(name)
        assert old.try_claim()
        try:
            assert not QLocalSocketTransport(name).try_claim()

            old.release()

            new = QLocalSocketTransport(name)
            try:
                assert new.try_claim(), "the released name must be free to claim"
            finally:
                new.release()
        finally:
            old.release()
            QLocalServer.removeServer(name)

    def test_releasing_twice_is_harmless(self, qapp):
        transport = QLocalSocketTransport(f"snipux-test-release-twice-{os.getpid()}")

        transport.release()
        transport.release()


class TestARefusedRecordingAnswersNo:
    """`_on_recording_requested` says whether it armed the recording. The
    overlay marks itself armed before it asks, so a refusal it never heard
    about left it showing a selection with no bar and no chooser."""

    RECT = QRectF(10, 20, 300, 200)

    def _controller(self, make_controller, monkeypatch, recorder_registry=None):
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=recorder_registry,
        )
        said = []
        monkeypatch.setattr(controller.notices, "say", said.append)
        return controller, said

    def _without_a_recorder(self, make_controller, monkeypatch):
        def no_recorder():
            raise platform.UnimplementedPlatformError("this platform", "recording")

        monkeypatch.setattr(platform.current, "build_recording_registry", no_recorder)
        return self._controller(make_controller, monkeypatch)

    def test_an_armed_recording_answers_yes(self, make_controller, monkeypatch):
        controller, _said = self._controller(
            make_controller, monkeypatch, RecorderRegistry([FakeRecordingBackend()])
        )

        assert controller.recording.request(self.RECT, "No delay") is True

    def test_no_recorder_answers_no_and_says_why(self, make_controller, monkeypatch):
        controller, said = self._without_a_recorder(make_controller, monkeypatch)

        assert controller.recording.request(self.RECT, "No delay") is False
        assert len(said) == 1

    def test_a_second_request_while_one_is_armed_answers_no(self, make_controller, monkeypatch):
        controller, said = self._controller(
            make_controller, monkeypatch, RecorderRegistry([FakeRecordingBackend()])
        )
        controller.recording.request(self.RECT, "No delay")
        armed = controller.recording.state.armed

        assert controller.recording.request(self.RECT, "No delay") is False
        assert controller.recording.state.armed == armed
        assert len(said) == 1

    def test_the_overlay_it_refuses_is_left_unarmed(self, make_controller, monkeypatch):
        controller, _said = self._without_a_recorder(make_controller, monkeypatch)
        overlay = OverlayWindow(
            make_capture_frame(), on_recording_requested=controller.recording.request
        )
        overlay._chooser.set_kind("record")
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)

        overlay._commit_selection(QRect(10, 20, 60, 40))

        assert overlay._armed_for_recording is False
        assert overlay._chooser.tab.isVisible()
        overlay.close()
