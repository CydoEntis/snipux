import errno
import os
import shutil
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QObject, QPointF, QRectF, QUrl, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QSystemTrayIcon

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
from snipux import output, platform, player, setup_desktop
from snipux.app.recorder import takes
from snipux.app.recorder.landing import finish_recording
from snipux.app.recorder.placement import usable_area_for
from snipux.capture import BackendRegistry
from snipux.flowbars import RecordingBar
from snipux.history.poster import Posters
from snipux.recording import RecorderRegistry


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
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))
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

    progressed = Signal(float)
    finished = Signal(str)
    failed = Signal(str)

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
        monkeypatch.setattr(player, "system_ffmpeg", lambda: "/usr/bin/ffmpeg")
        monkeypatch.setattr(player, "FfmpegExporter", _FakeFfmpegExporter)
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
        monkeypatch.setattr(player, "system_ffmpeg", lambda: "/usr/bin/ffmpeg")
        monkeypatch.setattr(player, "FfmpegExporter", _FakeFfmpegExporter)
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
        monkeypatch.setattr(player, "system_ffmpeg", lambda: None)
        monkeypatch.setattr(
            player, "GifExporter",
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
        monkeypatch.setattr(player, "system_ffmpeg", lambda: "/usr/bin/ffmpeg")
        monkeypatch.setattr(player, "FfmpegExporter", _SlowFfmpegExporter)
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
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))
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
        summary = controller.recording.bar.widget.summary.text()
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
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: messages.append(text))

        _record(controller, None, "No delay", "save")

        assert any("stop" in m.lower() for m in messages), messages
        # The record shortcut where there is one; either stops it.
        shortcut = setup_desktop.load_record_shortcut() or setup_desktop.load_shortcut()
        assert any(shortcut in m for m in messages), messages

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
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: messages.append(text))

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
        summary = controller.recording.bar.widget.summary.text()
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


class TestTheResultCardAfterARecording:
    """Where a card can be shown it stands in for both the finished bar and
    the "saved to" notice."""

    @pytest.fixture(autouse=True)
    def _cards_can_be_shown(self, monkeypatch):
        monkeypatch.setattr(
            platform.current, "shows_result_card", lambda: True, raising=False
        )
        # No decoding of the fake recording for its first frame.
        monkeypatch.setattr(Posters, "make", lambda self, paths: None)

    def _stopped(self, make_controller, monkeypatch, after="save"):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        monkeypatch.setattr(output, "copy_file_to_clipboard", lambda path: None)
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([FakeRecordingBackend()]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        said = []
        monkeypatch.setattr(
            controller.notices, "say", lambda text, picture=None: said.append(text)
        )
        monkeypatch.setattr(controller.editors, "open_player", lambda path: None)
        _record(controller, QRectF(0, 0, 100, 100), "No delay", after)
        _backend, path, _after = controller.recording.state.active
        Path(path).write_bytes(b"video")
        said.clear()
        controller.recording.stop()
        return controller, said

    def _offered(self, card):
        return [button.label for button in card.buttons]

    def test_it_replaces_the_bar_and_the_notice(self, make_controller, monkeypatch):
        controller, said = self._stopped(make_controller, monkeypatch)

        card = controller.cards.card
        assert card.title.text == "Recording saved"
        assert card.thumbnail.duration == "00:00"
        assert card.detail.text == "00:00 · MP4"
        assert self._offered(card) == ["Copy file", "Open folder", "Discard"]
        assert controller.recording.bar.widget is None
        assert said == []

    def test_a_copied_one_has_no_folder_to_show(self, make_controller, monkeypatch):
        controller, said = self._stopped(make_controller, monkeypatch, "instant")

        card = controller.cards.card
        assert card.title.text == "Recording copied"
        assert self._offered(card) == ["Copy file", "Discard"]
        assert said == []

    def test_opened_in_edit_offers_nothing(self, make_controller, monkeypatch):
        controller, said = self._stopped(make_controller, monkeypatch, "open")

        assert controller.cards.card.title.text == "Opened in Edit"
        assert self._offered(controller.cards.card) == []
        assert said == []

    def test_discard_removes_the_file(self, make_controller, monkeypatch, tmp_path):
        controller, _said = self._stopped(make_controller, monkeypatch)
        (landed,) = tmp_path.glob("*.mp4")
        card = controller.cards.card

        card.buttons[-1].click()

        assert not landed.exists()
        assert card.title.text == "Discarded"

    def test_the_next_snip_takes_it_down_before_the_grab(
        self, make_controller, monkeypatch
    ):
        controller, _said = self._stopped(make_controller, monkeypatch)
        seen = []
        capture = controller.snips._registry.capture
        monkeypatch.setattr(
            controller.snips._registry, "capture",
            lambda: seen.append(controller.cards.on_screen) or capture(),
        )

        controller.start_capture()

        assert seen == [False]
        controller.overlay.window.close()

    def test_none_is_shown_over_a_recording(self, make_controller, monkeypatch):
        controller, _said = self._stopped(make_controller, monkeypatch)
        controller.cards.close()

        _record(controller, QRectF(0, 0, 100, 100), "No delay", "save")

        assert not controller.cards.available()
        controller.recording.discard()
