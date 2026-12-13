"""Capturing on Wayland: grim, the portal and GNOME Shell."""

import os
import shutil
import subprocess
import sys
import time
from unittest.mock import Mock

import jeepney
import pytest
from PySide6.QtCore import QPointF, QRect, QSizeF
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication
from jeepney import HeaderFields

from snipux import app, dbus, log
from snipux.capture import Frame, screens as capture_screens
from snipux.capture.builders import build_wayland_registry
from snipux.capture.gnome_shell import GnomeShellHelperBackend
from snipux.capture.grim import GrimBackend
from snipux.capture.portal import PortalScreenshotBackend

from capture_fakes import (
    FakeQGuiApplication,
    FakeScreen,
    make_frame,
    set_session_type,
    write_placeholder_png,
)


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # QPixmap/QPainter (used by the Qt-native X11 backend and its test
    # doubles below) crash without a live QGuiApplication, even offscreen —
    # unlike plain QImage, which the rest of this file uses fine without one.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


WAYLAND_ONLY_BACKENDS = [
    GrimBackend,
    PortalScreenshotBackend,
    GnomeShellHelperBackend,
]


NOT_WAYLAND_SESSION_TYPES = ["x11", None]  # None means XDG_SESSION_TYPE unset


class TestWaylandBackendsRequireWaylandSession:
    """Covers "Wayland backends report unavailable when detect_session_type()
    is not 'wayland'" directly for each backend, rather than relying on one
    shared assumption — with grim/D-Bus mocked as present so the session
    type is provably the only thing gating availability here.
    """

    @pytest.mark.parametrize("backend_cls", WAYLAND_ONLY_BACKENDS)
    @pytest.mark.parametrize("session_type", NOT_WAYLAND_SESSION_TYPES)
    def test_unavailable_when_not_wayland(self, monkeypatch, backend_cls, session_type):
        set_session_type(monkeypatch, session_type)
        monkeypatch.setattr(shutil, "which", lambda b: f"/usr/bin/{b}")

        assert backend_cls().is_available() is False


class TestGrimBackend:
    def test_unavailable_when_binary_missing(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setattr(shutil, "which", lambda b: None)

        backend = GrimBackend()

        assert backend.is_available() is False
        assert "grim" in backend.unavailable_reason()

    def test_unavailable_off_wayland_even_with_binary_present(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        monkeypatch.setattr(shutil, "which", lambda b: f"/usr/bin/{b}")

        backend = GrimBackend()

        assert backend.is_available() is False
        assert backend.unavailable_reason() == "not a Wayland session"

    def test_available_when_wayland_and_binary_present(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setattr(shutil, "which", lambda b: f"/usr/bin/{b}")

        backend = GrimBackend()

        assert backend.is_available() is True
        assert backend.unavailable_reason() is None

    def test_capture_invokes_grim_and_returns_a_frame(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))

        recorded = []

        def fake_run(argv, **kwargs):
            recorded.append((argv, kwargs))
            # 2x2 raw PPM: the header, then three bytes per pixel.
            return Mock(returncode=0, stdout=b"P6\n2 2\n255\n" + bytes(range(12)))

        monkeypatch.setattr(subprocess, "run", fake_run)

        frame = GrimBackend().capture()

        argv, kwargs = recorded[0]
        # Raw PPM to stdout: no PNG compression and no temp file per snip.
        assert argv == ["grim", "-t", "ppm", "-"]
        assert kwargs["capture_output"] is True
        assert frame.logical_origin == QPointF(0, 0)
        assert frame.logical_size == QSizeF(50, 40)
        assert frame.image.size().width() == 2 and frame.image.size().height() == 2

    def test_capture_reports_a_failing_grim(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))

        def raising_run(argv, **kwargs):
            raise subprocess.CalledProcessError(1, argv)

        monkeypatch.setattr(subprocess, "run", raising_run)

        with pytest.raises(subprocess.CalledProcessError):
            GrimBackend().capture()

    def test_capture_rejects_output_qt_cannot_read(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))
        monkeypatch.setattr(
            subprocess, "run", lambda argv, **kw: Mock(returncode=0, stdout=b"junk")
        )

        with pytest.raises(RuntimeError, match="unreadable"):
            GrimBackend().capture()


class _NamedScreen(FakeScreen):
    def __init__(self, name: str, geometry: QRect):
        super().__init__(geometry)
        self._name = name

    def name(self) -> str:
        return self._name


def _ppm(width: int, height: int, rgb: tuple[int, int, int]) -> bytes:
    return f"P6\n{width} {height}\n255\n".encode() + bytes(rgb) * (width * height)


class _FakeGrim:
    """What `subprocess.Popen(["grim", ..., "-o", NAME, "-"])` hands back."""

    def __init__(self, data: bytes, returncode: int = 0):
        self._data = data
        self._returncode = returncode
        self.returncode = None

    def communicate(self, timeout=None):
        self.returncode = self._returncode
        return self._data, None

    def poll(self):
        return self.returncode


class TestGrimPerOutput:
    """Several monitors are grabbed by one grim each, at once, and laid out
    here -- about half the time of one grim compositing them itself."""

    def _two_screens(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        # A monitor at (0, 10) and a taller one to its right, as on a real
        # desk: the layout has a hole above the first.
        screens = [
            _NamedScreen("DP-1", QRect(0, 10, 4, 2)),
            _NamedScreen("HDMI-A-1", QRect(4, 0, 6, 4)),
        ]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))

    def test_each_output_is_grabbed_and_placed_where_its_screen_is(self, monkeypatch):
        self._two_screens(monkeypatch)
        outputs = {"DP-1": _ppm(4, 2, (200, 0, 0)), "HDMI-A-1": _ppm(6, 4, (0, 0, 200))}
        started = []

        def popen(argv, **kwargs):
            started.append(argv)
            return _FakeGrim(outputs[argv[argv.index("-o") + 1]])

        monkeypatch.setattr(subprocess, "Popen", popen)
        monkeypatch.setattr(
            subprocess, "run", Mock(side_effect=AssertionError("single grab used"))
        )

        frame = GrimBackend().capture()

        assert sorted(started) == [
            ["grim", "-t", "ppm", "-o", "DP-1", "-"],
            ["grim", "-t", "ppm", "-o", "HDMI-A-1", "-"],
        ]
        assert frame.logical_origin == QPointF(0, 0)
        assert frame.logical_size == QSizeF(10, 12)
        assert (frame.image.width(), frame.image.height()) == (10, 12)
        assert QColor(frame.image.pixel(1, 10)).red() == 200
        assert QColor(frame.image.pixel(5, 1)).blue() == 200
        # Where no monitor is: black, as grim's own composite has it.
        assert QColor(frame.image.pixel(1, 1)) == QColor(0, 0, 0)

    def test_a_scaled_desktop_is_laid_out_in_physical_pixels(self, monkeypatch):
        self._two_screens(monkeypatch)
        outputs = {"DP-1": _ppm(8, 4, (200, 0, 0)), "HDMI-A-1": _ppm(12, 8, (0, 0, 200))}
        monkeypatch.setattr(
            subprocess,
            "Popen",
            lambda argv, **kw: _FakeGrim(outputs[argv[argv.index("-o") + 1]]),
        )

        frame = GrimBackend().capture()

        assert frame.logical_size == QSizeF(10, 12)
        assert (frame.image.width(), frame.image.height()) == (20, 24)
        assert QColor(frame.image.pixel(2, 21)).red() == 200

    def _single_grab(self, monkeypatch):
        calls = []

        def run(argv, **kwargs):
            calls.append(argv)
            return Mock(returncode=0, stdout=_ppm(10, 12, (0, 200, 0)))

        monkeypatch.setattr(subprocess, "run", run)
        return calls

    def test_one_failed_output_falls_back_to_the_single_grab(self, monkeypatch):
        self._two_screens(monkeypatch)
        started = []

        def popen(argv, **kwargs):
            started.append(argv)
            failed = argv[argv.index("-o") + 1] == "DP-1"
            return _FakeGrim(b"" if failed else _ppm(6, 4, (0, 0, 200)), 1 if failed else 0)

        monkeypatch.setattr(subprocess, "Popen", popen)
        calls = self._single_grab(monkeypatch)
        backend = GrimBackend()

        frame = backend.capture()

        assert calls == [["grim", "-t", "ppm", "-"]]
        assert QColor(frame.image.pixel(1, 1)).green() == 200

        # And that layout is not tried per output again on the next snip.
        started.clear()
        backend.capture()
        assert started == []

    def test_screens_at_different_scales_fall_back_to_the_single_grab(self, monkeypatch):
        self._two_screens(monkeypatch)
        outputs = {"DP-1": _ppm(8, 4, (200, 0, 0)), "HDMI-A-1": _ppm(6, 4, (0, 0, 200))}
        monkeypatch.setattr(
            subprocess,
            "Popen",
            lambda argv, **kw: _FakeGrim(outputs[argv[argv.index("-o") + 1]]),
        )
        calls = self._single_grab(monkeypatch)

        GrimBackend().capture()

        assert calls == [["grim", "-t", "ppm", "-"]]

    def test_a_grim_that_cannot_start_falls_back_to_the_single_grab(self, monkeypatch):
        self._two_screens(monkeypatch)
        monkeypatch.setattr(
            subprocess, "Popen", Mock(side_effect=OSError("no grim"))
        )
        calls = self._single_grab(monkeypatch)

        GrimBackend().capture()

        assert calls == [["grim", "-t", "ppm", "-"]]

    def test_unnamed_screens_use_the_single_grab(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [FakeScreen(QRect(0, 0, 4, 2)), FakeScreen(QRect(4, 0, 6, 4))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))
        monkeypatch.setattr(
            subprocess, "Popen", Mock(side_effect=AssertionError("per output"))
        )
        calls = self._single_grab(monkeypatch)

        GrimBackend().capture()

        assert calls == [["grim", "-t", "ppm", "-"]]


class TestPortalScreenshotBackend:
    def test_is_available_only_under_wayland(self, monkeypatch):
        backend = PortalScreenshotBackend()

        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        assert backend.is_available() is True

        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        assert backend.is_available() is False

    def test_unavailable_reason_matches_availability(self, monkeypatch):
        backend = PortalScreenshotBackend()

        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        assert backend.unavailable_reason() is None

        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        assert backend.unavailable_reason() == "not a Wayland session"

    def test_subscribe_happens_before_send_request(self, monkeypatch, tmp_path):
        # The acceptance criterion this backend exists for: a fast-replying
        # portal's Response signal must never be able to arrive before this
        # backend has started listening for it.
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        order = []

        fake_filter_handle = Mock()
        fake_filter_handle.queue = Mock()

        def fake_subscribe(self, connection, request_path):
            order.append("subscribe")
            return fake_filter_handle

        def fake_send_request(self, connection, handle_token):
            order.append("send_request")

        monkeypatch.setattr(PortalScreenshotBackend, "_subscribe", fake_subscribe)
        monkeypatch.setattr(
            PortalScreenshotBackend, "_send_request", fake_send_request
        )

        image_path = tmp_path / "shot.png"
        write_placeholder_png(str(image_path))
        response = Mock(body=(0, {"uri": ("s", image_path.as_uri())}))
        fake_connection = Mock(unique_name=":1.23")
        fake_connection.recv_until_filtered = Mock(return_value=response)
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: fake_connection)

        frame = PortalScreenshotBackend().capture()

        assert order == ["subscribe", "send_request"]
        assert isinstance(frame, Frame)

    def test_capture_builds_a_frame_from_the_response_signal(self, monkeypatch, tmp_path):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))

        image_path = tmp_path / "shot.png"
        write_placeholder_png(str(image_path))
        response = Mock(body=(0, {"uri": ("s", image_path.as_uri())}))

        fake_connection = Mock(unique_name=":1.42")
        fake_filter_handle = Mock()
        fake_filter_handle.queue = Mock()
        fake_connection.filter = Mock(return_value=fake_filter_handle)
        fake_connection.recv_until_filtered = Mock(return_value=response)
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: fake_connection)

        frame = PortalScreenshotBackend().capture()

        assert fake_connection.filter.called
        assert fake_connection.send.called
        assert fake_connection.close.called
        assert frame.logical_origin == QPointF(0, 0)
        assert frame.logical_size == QSizeF(50, 40)
        assert not frame.image.isNull()

    def _answer_with(self, monkeypatch, path):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))
        connection = Mock(unique_name=":1.42")
        connection.filter = Mock(return_value=Mock(queue=Mock()))
        connection.recv_until_filtered = Mock(
            return_value=Mock(body=(0, {"uri": ("s", path.as_uri())}))
        )
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

    def test_the_file_the_portal_left_behind_is_removed_once_read(self, monkeypatch, tmp_path):
        path = tmp_path / "Screenshot.png"
        write_placeholder_png(str(path))
        self._answer_with(monkeypatch, path)

        frame = PortalScreenshotBackend().capture()

        assert not frame.image.isNull()
        assert not path.exists()

    def test_a_file_older_than_the_request_is_left_alone(self, monkeypatch, tmp_path):
        path = tmp_path / "holiday.png"
        write_placeholder_png(str(path))
        hour_ago = time.time() - 3600
        os.utime(path, (hour_ago, hour_ago))
        self._answer_with(monkeypatch, path)

        assert not PortalScreenshotBackend().capture().image.isNull()
        assert path.exists()

    @pytest.mark.skipif(sys.platform == "win32", reason="making a link needs a privilege")
    def test_a_link_is_left_alone_and_so_is_what_it_points_at(self, monkeypatch, tmp_path):
        real = tmp_path / "real.png"
        write_placeholder_png(str(real))
        link = tmp_path / "link.png"
        link.symlink_to(real)
        self._answer_with(monkeypatch, link)

        assert not PortalScreenshotBackend().capture().image.isNull()
        assert link.is_symlink() and real.exists()

    def test_a_file_that_cannot_be_removed_costs_the_capture_nothing(
        self, monkeypatch, tmp_path
    ):
        path = tmp_path / "Screenshot.png"
        write_placeholder_png(str(path))
        self._answer_with(monkeypatch, path)
        monkeypatch.setattr(os, "remove", Mock(side_effect=PermissionError("no")))
        monkeypatch.setattr(log, "note", lambda text: None)

        assert not PortalScreenshotBackend().capture().image.isNull()

    def test_capture_sends_modal_false_so_a_windowless_caller_still_gets_a_dialog(
        self, monkeypatch, tmp_path
    ):
        # SNX-67: a process the keybinding just spawned has no window yet,
        # so it has no parent to hand the portal for a *modal* dialog. If
        # the request leaves `modal` at the spec default (true), GNOME's
        # portal backend refuses without ever showing the dialog. Asserting
        # the actual option sent is what pins this down, rather than just
        # trusting a comment.
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))

        image_path = tmp_path / "shot.png"
        write_placeholder_png(str(image_path))
        response = Mock(body=(0, {"uri": ("s", image_path.as_uri())}))

        fake_connection = Mock(unique_name=":1.42")
        fake_filter_handle = Mock()
        fake_filter_handle.queue = Mock()
        fake_connection.filter = Mock(return_value=fake_filter_handle)
        fake_connection.recv_until_filtered = Mock(return_value=response)
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: fake_connection)

        PortalScreenshotBackend().capture()

        sent_message = fake_connection.send.call_args[0][0]
        _parent_window, options = sent_message.body
        assert options["modal"] == ("b", False)
        assert options["interactive"] == ("b", False)

    @pytest.mark.parametrize(
        "response_code,expected_text",
        [
            (1, "cancelled"),
            (2, "response code 2"),
            (3, "response code 3"),
        ],
    )
    def test_capture_raises_when_response_code_is_nonzero(
        self, monkeypatch, response_code, expected_text
    ):
        # response code 1 = user cancelled, 2 = other error (and anything
        # else the spec doesn't define falls in with 2). Either way
        # `results` carries no "uri", so this must fail with a clear
        # RuntimeError rather than a bare KeyError on results["uri"] — and
        # cancelled vs. error must read as distinct messages, each telling
        # the user what to do about it, not a real portal being involved.
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")

        response = Mock(body=(response_code, {}))
        fake_connection = Mock(unique_name=":1.42")
        fake_filter_handle = Mock()
        fake_filter_handle.queue = Mock()
        fake_connection.filter = Mock(return_value=fake_filter_handle)
        fake_connection.recv_until_filtered = Mock(return_value=response)
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: fake_connection)

        with pytest.raises(RuntimeError, match=expected_text):
            PortalScreenshotBackend().capture()

        assert fake_connection.close.called

    def test_cancelled_and_error_messages_are_distinct_and_actionable(self, monkeypatch):
        # Belt-and-braces on top of the parametrized test above: cancelled
        # tells the user to retry and approve the prompt, while an error
        # points at the portal installation instead — mixing those up would
        # send a cancelled user chasing a package install that isn't broken.
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")

        def make_connection(response_code):
            response = Mock(body=(response_code, {}))
            fake_connection = Mock(unique_name=":1.42")
            fake_filter_handle = Mock()
            fake_filter_handle.queue = Mock()
            fake_connection.filter = Mock(return_value=fake_filter_handle)
            fake_connection.recv_until_filtered = Mock(return_value=response)
            return fake_connection

        monkeypatch.setattr(
            dbus, "open_dbus_connection", lambda bus: make_connection(1)
        )
        with pytest.raises(RuntimeError) as cancelled_excinfo:
            PortalScreenshotBackend().capture()

        monkeypatch.setattr(
            dbus, "open_dbus_connection", lambda bus: make_connection(2)
        )
        with pytest.raises(RuntimeError) as error_excinfo:
            PortalScreenshotBackend().capture()

        cancelled_message = str(cancelled_excinfo.value)
        error_message = str(error_excinfo.value)
        assert cancelled_message != error_message
        assert "press the shortcut again" in cancelled_message
        assert "xdg-desktop-portal" in error_message


class TestGnomeShellHelperBackend:
    @staticmethod
    def _shell_owner_connection(monkeypatch, owned=True):
        reply = Mock(body=(owned,))
        reply.header.message_type = jeepney.MessageType.method_return
        connection = Mock()
        connection.send_and_get_reply.return_value = reply
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)
        return connection

    def test_is_available_only_under_wayland(self, monkeypatch):
        backend = GnomeShellHelperBackend()
        self._shell_owner_connection(monkeypatch)

        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        assert backend.is_available() is True

        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        assert backend.is_available() is False

    def test_unavailable_reason_matches_availability(self, monkeypatch):
        backend = GnomeShellHelperBackend()
        self._shell_owner_connection(monkeypatch)

        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        assert backend.unavailable_reason() is None

        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        assert backend.unavailable_reason() == "not a Wayland session"

    def test_unavailable_when_gnome_shell_has_no_session_bus_owner(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        self._shell_owner_connection(monkeypatch, owned=False)

        backend = GnomeShellHelperBackend()

        assert backend.is_available() is False
        assert "not running" in backend.unavailable_reason()

    def test_capture_returns_a_frame_when_screenshot_succeeds(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))

        def fake_send_and_get_reply(message):
            # The filename this backend supplied is the call's last arg;
            # write the placeholder there so the backend's own QImage load
            # succeeds, exactly like the shell-out backends' fake_run does.
            path = message.body[-1]
            write_placeholder_png(path)
            return Mock(body=(True, path))

        fake_connection = Mock()
        fake_connection.send_and_get_reply = Mock(side_effect=fake_send_and_get_reply)
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: fake_connection)

        frame = GnomeShellHelperBackend().capture()

        assert frame.logical_origin == QPointF(0, 0)
        assert frame.logical_size == QSizeF(50, 40)
        assert not frame.image.isNull()
        assert fake_connection.close.called

    def test_capture_raises_when_screenshot_reports_failure(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))

        fake_connection = Mock()
        fake_connection.send_and_get_reply = Mock(return_value=Mock(body=(False, "")))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: fake_connection)

        with pytest.raises(RuntimeError):
            GnomeShellHelperBackend().capture()

    def test_capture_cleans_up_its_temp_file_on_success_and_on_failure(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))

        seen_paths = []

        def fake_send_and_get_reply_success(message):
            path = message.body[-1]
            seen_paths.append(path)
            write_placeholder_png(path)
            return Mock(body=(True, path))

        fake_connection = Mock()
        fake_connection.send_and_get_reply = Mock(side_effect=fake_send_and_get_reply_success)
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: fake_connection)

        GnomeShellHelperBackend().capture()

        assert not os.path.exists(seen_paths[0])

        def fake_send_and_get_reply_failure(message):
            path = message.body[-1]
            seen_paths.append(path)
            return Mock(body=(False, path))

        fake_connection.send_and_get_reply = Mock(side_effect=fake_send_and_get_reply_failure)

        with pytest.raises(RuntimeError):
            GnomeShellHelperBackend().capture()

        assert not os.path.exists(seen_paths[1])


class TestGnomeShellHelperBackendAnswers:
    """What current GNOME Shells actually answer, measured on GNOME 46: the
    Screenshot service refuses callers not on its allowlist, and the old
    address has no such method at all."""

    @staticmethod
    def _error(text):
        reply = Mock(body=(text,))
        reply.header.message_type = jeepney.MessageType.error
        return reply

    def _backend(self, monkeypatch, replies):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setattr(
            capture_screens, "QGuiApplication", FakeQGuiApplication([FakeScreen(QRect(0, 0, 50, 40))])
        )
        sent = []

        def reply(message):
            sent.append(message)
            answer = replies[len(sent) - 1]
            return answer if isinstance(answer, Mock) else answer(message)

        connection = Mock()
        connection.send_and_get_reply = Mock(side_effect=reply)
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)
        return GnomeShellHelperBackend(), sent

    def test_a_refusal_is_read_as_one_and_every_answer_is_named(self, monkeypatch):
        backend, _sent = self._backend(monkeypatch, [
            self._error("Screenshot is not allowed"),
            self._error("No such method \u201cScreenshot\u201d"),
        ])

        with pytest.raises(RuntimeError) as raised:
            backend.capture()

        message = str(raised.value)
        assert "Screenshot is not allowed" in message
        assert "No such method" in message
        assert "unpack" not in message

    def test_the_current_address_is_asked_first(self, monkeypatch):
        backend, sent = self._backend(monkeypatch, [
            self._error("Screenshot is not allowed"),
            self._error("No such method"),
        ])

        with pytest.raises(RuntimeError):
            backend.capture()

        assert sent[0].header.fields[HeaderFields.destination] == "org.gnome.Shell.Screenshot"
        assert sent[0].header.fields[HeaderFields.path] == "/org/gnome/Shell/Screenshot"

    def test_an_older_shell_that_answers_the_old_address_still_works(self, monkeypatch):
        def succeed(message):
            path = message.body[-1]
            write_placeholder_png(path)
            return Mock(body=(True, path))

        backend, _sent = self._backend(
            monkeypatch, [self._error("The name is not activatable"), succeed]
        )

        frame = backend.capture()

        assert not frame.image.isNull()


class TestPortalRefusalSaysWhatToDo:
    def test_a_refused_request_points_at_the_permission_prompt_first(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setattr(
            capture_screens, "QGuiApplication", FakeQGuiApplication([FakeScreen(QRect(0, 0, 50, 40))])
        )
        connection = Mock(unique_name=":1.23")
        connection.recv_until_filtered = Mock(return_value=Mock(body=(2, {})))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        with pytest.raises(RuntimeError) as raised:
            PortalScreenshotBackend().capture()

        assert "allow" in str(raised.value)


class TestWaylandRegistryOrdering:
    def test_registers_backends_in_the_required_order(self):
        registry = build_wayland_registry()

        assert [backend.name() for backend in registry] == [
            "kwin-screenshot",
            "grim",
            "portal",
            "gnome-shell-helper",
        ]


class TestWaylandRegistryFailover:
    def test_capture_falls_through_past_failing_backends(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setattr(shutil, "which", lambda b: f"/usr/bin/{b}")
        good_frame = make_frame()
        monkeypatch.setattr(
            GrimBackend, "capture", Mock(side_effect=RuntimeError("grim boom"))
        )
        monkeypatch.setattr(
            PortalScreenshotBackend,
            "capture",
            Mock(side_effect=RuntimeError("portal boom")),
        )
        monkeypatch.setattr(
            GnomeShellHelperBackend, "capture", Mock(return_value=good_frame)
        )
        monkeypatch.setattr(
            GnomeShellHelperBackend, "is_available", lambda self: True
        )

        registry = build_wayland_registry()
        frame = registry.capture()

        assert frame is good_frame
