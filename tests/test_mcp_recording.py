"""`start_recording`, `stop_recording` and `record_screen`, with a recorder
that writes a placeholder file and records nothing."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF

from mcp_support import (  # noqa: F401 - qapp and two_screens are fixtures
    FakeRecorder, FakeSystem, call, qapp, tools, two_screens, words_in,
)
from snipux import config
from snipux.recording import RecordingPartsError


class TestStartingAndStopping:
    def test_a_region_is_recorded_into_the_recordings_folder(self, two_screens):
        recorder = FakeRecorder()
        box = tools(recorder=recorder)

        started = call(
            box, "start_recording", region={"x": 10, "y": 20, "width": 300, "height": 200}
        )
        stopped = call(box, "stop_recording")

        rect, path, audio, _options = recorder.started[0]
        assert rect == QRectF(10, 20, 300, 200)
        assert Path(path).parent == config.load_recording_folder()
        assert audio == "off"
        assert "without sound" in words_in(started)
        assert recorder.stopped == 1
        assert path in words_in(stopped)
        assert "2.0 MB" in words_in(stopped)

    def test_the_whole_desktop_is_recorded_when_nothing_narrower_is_asked(self, two_screens):
        recorder = FakeRecorder()

        call(tools(recorder=recorder), "start_recording")

        assert recorder.started[0][0] is None

    def test_one_recording_at_a_time(self, two_screens):
        recorder = FakeRecorder()
        box = tools(recorder=recorder)
        call(box, "start_recording")

        second = call(box, "start_recording", screen=1)

        assert second["isError"] is True
        assert "already recording" in words_in(second)
        assert len(recorder.started) == 1

    def test_stopping_with_nothing_going_says_so(self):
        result = call(tools(), "stop_recording")

        assert result["isError"] is True
        assert "not recording" in words_in(result)

    def test_sound_this_computer_cannot_record_is_refused_with_why(self, two_screens):
        recorder = FakeRecorder()
        system = FakeSystem(unavailable_sound=("mic",))

        result = call(tools(recorder=recorder, system=system), "start_recording", audio="both")

        assert result["isError"] is True
        assert "No microphone." in words_in(result)
        assert recorder.started == []

    def test_both_sounds_on_a_recorder_that_takes_one_records_the_microphone(self, two_screens):
        recorder = FakeRecorder()

        result = call(tools(recorder=recorder), "start_recording", audio="both")

        assert recorder.started[0][2] == "mic"
        assert "with the microphone" in words_in(result)

    def test_the_recorders_warning_is_passed_on(self, two_screens):
        box = tools(recorder=FakeRecorder(warning="The sound stopped halfway."))
        call(box, "start_recording")

        assert "The sound stopped halfway." in words_in(call(box, "stop_recording"))

    def test_pieces_that_could_not_be_joined_are_named(self, two_screens):
        failure = RecordingPartsError("ffmpeg failed", ["/tmp/a.webm", "/tmp/b.webm"])
        box = tools(recorder=FakeRecorder(fail_stop=failure))
        call(box, "start_recording")

        result = call(box, "stop_recording")

        assert result["isError"] is True
        assert "/tmp/a.webm, /tmp/b.webm" in words_in(result)
        # And it is over: the next start is not refused as a second one.
        assert call(box, "start_recording")["isError"] is False

    def test_a_recording_left_going_is_stopped_when_the_server_closes(self, two_screens):
        recorder = FakeRecorder()
        box = tools(recorder=recorder)
        call(box, "start_recording")

        box.close()

        assert recorder.stopped == 1


class TestRecordingForAWhile:
    def test_it_records_for_the_seconds_asked_then_stops(self, two_screens):
        recorder, waited = FakeRecorder(), []

        result = call(tools(recorder=recorder, waited=waited), "record_screen", seconds=3, screen=0)

        assert waited == [3]
        assert recorder.started[0][0] == QRectF(0, 0, 400, 300)
        assert recorder.stopped == 1
        assert result["isError"] is False

    def test_too_long_is_refused_before_anything_starts(self):
        recorder = FakeRecorder()

        result = call(tools(recorder=recorder), "record_screen", seconds=3600)

        assert result["isError"] is True
        assert recorder.started == []
