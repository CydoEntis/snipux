"""Recording on GNOME: Shell's screencast itself."""

from unittest.mock import Mock

import pytest
from PyQt6.QtCore import QRectF
from jeepney import HeaderFields

from snipux import dbus
from snipux.recording import RecordingOptions
from snipux.recording.gnome import GnomeScreencastBackend

from recording_fakes import error_reply, fake_connection


class TestGnomeScreencastBackendIsAvailable:
    def test_true_when_the_property_reports_supported(self, monkeypatch):
        connection = fake_connection(reply=Mock(body=(("b", True),)))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        backend = GnomeScreencastBackend()

        assert backend.is_available() is True
        assert backend.unavailable_reason() is None

    def test_false_with_a_reason_when_the_property_reports_unsupported(self, monkeypatch):
        connection = fake_connection(reply=Mock(body=(("b", False),)))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        backend = GnomeScreencastBackend()

        assert backend.is_available() is False
        reason = backend.unavailable_reason()
        assert reason is not None
        assert "ScreencastSupported" in reason

    def test_false_with_a_distinct_reason_when_the_lookup_raises(self, monkeypatch):
        # Connection refused, no such interface, no such property, or a
        # malformed reply are all real, distinct ways this can fail -- the
        # reason should name what actually went wrong, not reuse the
        # "unsupported" message above.
        monkeypatch.setattr(
            dbus,
            "open_dbus_connection",
            lambda bus: (_ for _ in ()).throw(ConnectionRefusedError("no bus")),
        )

        backend = GnomeScreencastBackend()

        assert backend.is_available() is False
        reason = backend.unavailable_reason()
        assert reason is not None
        assert "ConnectionRefusedError" in reason
        assert "no bus" in reason

    def test_the_two_failure_reasons_are_distinct_from_each_other(self, monkeypatch):
        connection = fake_connection(reply=Mock(body=(("b", False),)))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)
        unsupported_reason = GnomeScreencastBackend().unavailable_reason()

        monkeypatch.setattr(
            dbus,
            "open_dbus_connection",
            lambda bus: (_ for _ in ()).throw(RuntimeError("boom")),
        )
        error_reason = GnomeScreencastBackend().unavailable_reason()

        assert unsupported_reason != error_reason


class TestGnomeScreencastBackendAddressing:
    """SNX: GNOME 41 split Screencast out of the main shell object into a
    service of its own. Shell 46 answers only at the new address and
    returns a plain "No such interface" D-Bus error at the old one -- which
    this backend used to treat as a malformed reply, so the only Wayland
    recording route reported itself unavailable on every modern GNOME.
    """

    def test_prefers_the_split_screencast_service_address(self, monkeypatch):
        connection = fake_connection(reply=Mock(body=(("b", True),)))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        assert GnomeScreencastBackend().is_available() is True

        message = connection.send_and_get_reply.call_args[0][0]
        assert message.header.fields[HeaderFields.path] == "/org/gnome/Shell/Screencast"
        assert (
            message.header.fields[HeaderFields.destination]
            == "org.gnome.Shell.Screencast"
        )

    def test_falls_back_to_the_legacy_address_when_the_split_one_is_absent(
        self, monkeypatch
    ):
        connection = Mock()
        connection.send_and_get_reply = Mock(
            side_effect=[
                error_reply('No such interface "org.gnome.Shell.Screencast"'),
                Mock(body=(("b", True),)),
            ]
        )
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        assert GnomeScreencastBackend().is_available() is True

        message = connection.send_and_get_reply.call_args[0][0]
        assert message.header.fields[HeaderFields.path] == "/org/gnome/Shell"

    def test_start_addresses_whichever_object_the_probe_settled_on(self, monkeypatch):
        # Both halves of one recording must talk to the same object; Shell
        # tracks the recording there.
        connection = Mock()
        connection.send_and_get_reply = Mock(
            side_effect=[
                error_reply("No such interface"),
                Mock(body=(("b", True),)),
                Mock(body=(True, "/tmp/out.webm")),
            ]
        )
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        backend = GnomeScreencastBackend()
        assert backend.is_available() is True
        backend.start(QRectF(0, 0, 10, 10), "/tmp/out.webm")

        message = connection.send_and_get_reply.call_args[0][0]
        assert message.header.fields[HeaderFields.member] == "ScreencastArea"
        assert message.header.fields[HeaderFields.path] == "/org/gnome/Shell"

    def test_the_unavailable_reason_carries_the_real_dbus_error_text(self, monkeypatch):
        connection = fake_connection(
            reply=error_reply('No such interface "org.gnome.Shell.Screencast"')
        )
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        reason = GnomeScreencastBackend().unavailable_reason()

        assert "No such interface" in reason
        # The regression this guards: an error body is a 1-tuple of a
        # string, the same shape as a Properties.Get variant, so unpacking
        # one as the other turned every such failure into the useless
        # "too many values to unpack (expected 2)".
        assert "unpack" not in reason

    def test_start_raises_with_the_dbus_error_text(self, monkeypatch):
        connection = fake_connection(reply=error_reply("Access denied"))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        with pytest.raises(RuntimeError) as excinfo:
            GnomeScreencastBackend().start(QRectF(0, 0, 10, 10), "/tmp/out.webm")

        assert "Access denied" in str(excinfo.value)


class TestGnomeScreencastBackendStart:
    RECT = QRectF(10.4, 20.6, 99.5, 49.2)
    PATH = "/tmp/snipux-recording.webm"

    def test_calls_screencast_area_with_rounded_geometry_and_configured_options(
        self, monkeypatch
    ):
        # draw-cursor/framerate are the backend's `options`, not the `{}`
        # placeholder the first version sent.
        connection = fake_connection(reply=Mock(body=(True, self.PATH)))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        GnomeScreencastBackend().start(self.RECT, self.PATH)

        message = connection.send_and_get_reply.call_args[0][0]
        assert message.header.fields[HeaderFields.interface] == (
            "org.gnome.Shell.Screencast"
        )
        assert message.header.fields[HeaderFields.member] == "ScreencastArea"
        assert message.header.fields[HeaderFields.signature] == "iiiisa{sv}"
        # left/top/right/bottom rounded independently, then width/height
        # taken as the difference -- not independently-rounded width/height
        # -- same as Frame.crop() in capture.py.
        left = round(self.RECT.left())
        top = round(self.RECT.top())
        width = round(self.RECT.left() + self.RECT.width()) - left
        height = round(self.RECT.top() + self.RECT.height()) - top
        options = {"draw-cursor": ("b", True), "framerate": ("i", 30)}
        assert message.body == (left, top, width, height, self.PATH, options)

    def test_screencast_area_options_reflect_disabled_cursor_and_a_different_rate(
        self, monkeypatch
    ):
        connection = fake_connection(reply=Mock(body=(True, self.PATH)))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)
        backend = GnomeScreencastBackend()
        backend.set_options(RecordingOptions(frame_rate=15, draw_cursor=False))

        backend.start(self.RECT, self.PATH)

        message = connection.send_and_get_reply.call_args[0][0]
        options = message.body[-1]
        assert options == {"draw-cursor": ("b", False), "framerate": ("i", 15)}

    def test_holds_the_connection_open_after_a_successful_start(self, monkeypatch):
        # Shell keys the live recording to the connection that started it,
        # so closing it here is what truncated the file (measured on Shell
        # 46: frozen at 4029 bytes, duration=N/A). This test asserted the
        # opposite until a real session disproved it.
        connection = fake_connection(reply=Mock(body=(True, self.PATH)))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        GnomeScreencastBackend().start(self.RECT, self.PATH)

        assert not connection.close.called

    def test_closes_the_connection_when_starting_fails(self, monkeypatch):
        # Nothing is recording, so there is no lifeline worth keeping --
        # holding it would leak a socket per failed start.
        connection = fake_connection(reply=Mock(body=(False, self.PATH)))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        with pytest.raises(RuntimeError):
            GnomeScreencastBackend().start(self.RECT, self.PATH)

        assert connection.close.called

    def test_raises_when_screencast_area_reports_failure(self, monkeypatch):
        connection = fake_connection(reply=Mock(body=(False, self.PATH)))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        with pytest.raises(RuntimeError):
            GnomeScreencastBackend().start(self.RECT, self.PATH)

    def test_returns_the_filename_gnome_reports_rather_than_the_one_requested(
        self, monkeypatch
    ):
        # Shell picks the container and appends .webm to any path not
        # already named that way, so the app's .mp4 temp file comes back as
        # .mp4.webm. Rejecting that mismatch -- which this test used to
        # assert -- failed every real GNOME recording *after* Shell had
        # already started one, orphaning the recording and the file.
        actual_path = "/home/user/Videos/Screencasts/from-2026.webm"
        connection = fake_connection(reply=Mock(body=(True, actual_path)))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        assert GnomeScreencastBackend().start(self.RECT, self.PATH) == actual_path

    def test_raises_when_gnome_reports_a_relative_path(self, monkeypatch):
        # Older Shell versions resolve a non-absolute filename against
        # their own videos directory; nothing downstream could then find
        # the file to stat, move or reference on the clipboard.
        connection = fake_connection(reply=Mock(body=(True, "from-2026.webm")))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        with pytest.raises(RuntimeError) as excinfo:
            GnomeScreencastBackend().start(self.RECT, self.PATH)

        assert "from-2026.webm" in str(excinfo.value)


class TestGnomeScreencastBackendStartWholeScreen:
    """`rect=None` means the whole virtual desktop, per
    docs/design/recording.md's `Screencast(sa{sv})` route -- a distinct
    D-Bus call from `ScreencastArea`, not a monitor-sized region, since a
    region isn't reliably distinguishable from "whole screen" on a
    multi-monitor desktop.
    """

    PATH = "/tmp/snipux-recording-fullscreen.webm"

    def test_calls_screencast_with_no_geometry_and_configured_options(self, monkeypatch):
        # SNX-124 ticket 9: same options as ScreencastArea -- see that
        # class's own test for why this is no longer a bare `{}`.
        connection = fake_connection(reply=Mock(body=(True, self.PATH)))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        GnomeScreencastBackend().start(None, self.PATH)

        message = connection.send_and_get_reply.call_args[0][0]
        assert message.header.fields[HeaderFields.interface] == (
            "org.gnome.Shell.Screencast"
        )
        assert message.header.fields[HeaderFields.member] == "Screencast"
        assert message.header.fields[HeaderFields.signature] == "sa{sv}"
        options = {"draw-cursor": ("b", True), "framerate": ("i", 30)}
        assert message.body == (self.PATH, options)

    def test_holds_the_connection_open_after_a_successful_start(self, monkeypatch):
        # Same lifeline rule as a region recording -- see the region
        # class's version of this test.
        connection = fake_connection(reply=Mock(body=(True, self.PATH)))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        GnomeScreencastBackend().start(None, self.PATH)

        assert not connection.close.called

    def test_raises_when_screencast_reports_failure(self, monkeypatch):
        connection = fake_connection(reply=Mock(body=(False, self.PATH)))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        with pytest.raises(RuntimeError):
            GnomeScreencastBackend().start(None, self.PATH)

    def test_returns_the_filename_gnome_reports_rather_than_the_one_requested(
        self, monkeypatch
    ):
        # Same renaming rule as a region recording.
        actual_path = "/home/user/Videos/Screencasts/from-2026.webm"
        connection = fake_connection(reply=Mock(body=(True, actual_path)))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)

        assert GnomeScreencastBackend().start(None, self.PATH) == actual_path


class TestGnomeScreencastBackendStop:
    @staticmethod
    def _started(monkeypatch, stop_reply):
        """A backend that has genuinely been through `start()`, so it holds
        the connection `stop()` has to reuse.
        """
        connection = fake_connection(reply=Mock(body=(True, "/tmp/out.webm")))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)
        backend = GnomeScreencastBackend()
        backend.start(QRectF(0, 0, 10, 10), "/tmp/out.webm")
        connection.send_and_get_reply = Mock(return_value=stop_reply)
        return backend, connection

    def test_calls_stop_screencast_and_returns_cleanly_on_success(self, monkeypatch):
        backend, connection = self._started(monkeypatch, Mock(body=(True,)))

        backend.stop()  # must not raise

        message = connection.send_and_get_reply.call_args[0][0]
        assert message.header.fields[HeaderFields.member] == "StopScreencast"
        assert connection.close.called

    def test_raises_when_stop_screencast_reports_failure(self, monkeypatch):
        backend, _connection = self._started(monkeypatch, Mock(body=(False,)))

        with pytest.raises(RuntimeError):
            backend.stop()

    def test_reuses_the_connection_start_opened_rather_than_a_fresh_one(self, monkeypatch):
        # The inverse of what this file asserted before a live GNOME Shell
        # 46 session was available: Shell keys the in-progress recording to
        # the connection that started it, so StopScreencast() on any other
        # connection answers False and leaves the recording running.
        started = fake_connection(reply=Mock(body=(True, "/tmp/out.webm")))
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: started)
        backend = GnomeScreencastBackend()
        backend.start(QRectF(0, 0, 10, 10), "/tmp/out.webm")

        opened_later = []

        def make_connection(bus):
            connection = fake_connection(reply=Mock(body=(True,)))
            opened_later.append(connection)
            return connection

        monkeypatch.setattr(dbus, "open_dbus_connection", make_connection)
        started.send_and_get_reply = Mock(return_value=Mock(body=(True,)))

        backend.stop()

        assert opened_later == []
        assert started.send_and_get_reply.called
        assert started.close.called

    def test_raises_when_there_is_no_recording_to_stop(self):
        # Better than quietly opening a connection and asking Shell to stop
        # a recording this backend never started -- which is what the old
        # fresh-connection shape did, and always got False for.
        with pytest.raises(RuntimeError):
            GnomeScreencastBackend().stop()

    def test_cannot_pause_without_a_system_ffmpeg(self):
        # org.gnome.Shell.Screencast has no pause call at all; pausing is
        # pieces joined by ffmpeg (TestGnomePauseAndResume), and conftest's
        # machine has none.
        assert GnomeScreencastBackend().can_pause is False


class TestGnomeProbeDoesNotHang:
    def test_the_probe_gives_up_on_a_shell_that_never_answers(self, monkeypatch):
        connection = fake_connection(reply_error=TimeoutError())
        monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus: connection)
        backend = GnomeScreencastBackend()

        assert backend.is_available() is False

        assert all(
            call.kwargs["timeout"] > 0
            for call in connection.send_and_get_reply.call_args_list
        )
        assert connection.close.called
