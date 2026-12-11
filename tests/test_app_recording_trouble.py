import os
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QRect, QRectF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from app_support import (
    FakeCaptureBackend,
    FakeRecordingBackend,
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _record,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    make_capture_frame,
    make_controller,
    make_transport_state,
    qapp,
)
from snipux import output, platform, setup_desktop
from snipux.flowbars import RecordingBar
from snipux.app.recorder import takes
from snipux.capture import BackendRegistry
from snipux.overlay import OverlayWindow
from snipux.recording import RecorderRegistry, RecordingError, RecordingPartsError


# The real ones, for the tests that are about them: every other test gets a
# folder of its own, so that no test run sweeps -- or recovers into the home
# folder -- what another run or a real recording has there.
_REAL_RECORDING_TEMP_DIR = takes.recording_temp_dir


_REAL_RECOVERED_FOLDER = takes.recovered_folder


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
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))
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

    def test_discard_says_so_on_the_bar(self, make_controller, monkeypatch):
        controller, backend = self._start_a_recording(make_controller, monkeypatch)
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )
        bar = controller.recording.bar.widget

        controller.recording.discard()

        assert bar.state() == RecordingBar.DISCARDED
        assert bar.summary.text() == "Recording discarded"
        assert calls == []

    def test_with_no_bar_discard_says_so_in_a_notification(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._start_a_recording(make_controller, monkeypatch)
        said = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))
        controller.recording.bar.close()

        controller.recording.discard()

        assert said == ["Recording discarded."]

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
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))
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
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))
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
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))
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
        overlay.chooser.set_kind("record")
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)

        overlay.commit_selection(QRect(10, 20, 60, 40))

        assert overlay.recording.armed is False
        overlay.close()
