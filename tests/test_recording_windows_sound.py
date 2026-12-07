"""The computer's own sound, recorded beside the picture on Windows."""

import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QRect, QRectF
from PySide6.QtMultimedia import QMediaFormat
from PySide6.QtWidgets import QApplication

from snipux.recording import AUDIO_MIC, AUDIO_OFF, AUDIO_SYSTEM
from snipux.recording.windows import region_worker
from snipux.recording.windows.region_worker import RegionCropWorker

from recording_fakes import (
    FakeAudioInput,
    FakeRecorder,
    FakeScreenCapture,
    FakeVideoFrameInput,
    make_frame,
    windows_backend,
)

REGION = QRectF(0, 0, 100, 100)
EITHER_PATH = pytest.mark.parametrize("rect", [None, REGION])


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


class FakeSound:
    def __init__(self, calls):
        self.calls = calls
        self.buffer_input = object()
        self.began_at = []
        self.warning = None

    def begin(self, at):
        self.began_at.append(at)

    def resume(self, seconds_out=None):
        self.calls.append(("sound.resume", seconds_out))

    def take_warning(self):
        warning, self.warning = self.warning, None
        return warning

    def __getattr__(self, name):
        return lambda: self.calls.append(f"sound.{name}")


@pytest.fixture
def calls():
    return []


@pytest.fixture
def sound(calls):
    return FakeSound(calls)


@pytest.fixture
def backend(sound, calls):
    class Recorder(FakeRecorder):
        def record(self):
            calls.append("recorder.record")
            super().record()

        def pause(self):
            calls.append("recorder.pause")
            super().pause()

        def stop(self):
            calls.append("recorder.stop")
            super().stop()

    made = windows_backend(
        recorder_factory=Recorder, system_sound_factory=lambda: sound,
        audio_input_factory=FakeAudioInput,
    )
    made.set_audio_source(AUDIO_SYSTEM)
    return made


def session_of(backend):
    pipeline = backend._pipeline
    return getattr(pipeline, "encode_session", None) or pipeline.session


class TestWiring:
    @EITHER_PATH
    def test_it_joins_the_session_that_is_encoded(self, backend, sound, rect):
        backend.start(rect, "C:/tmp/out.mp4")

        assert session_of(backend).audio_buffer_input is sound.buffer_input
        assert session_of(backend).audio_input is None
        assert (
            backend._pipeline.recorder.media_format.audioCodec()
            == QMediaFormat.AudioCodec.AAC
        )

    @EITHER_PATH
    def test_it_is_listening_before_the_recorder_rolls(self, backend, calls, rect):
        backend.start(rect, "C:/tmp/out.mp4")

        assert calls == ["sound.start", "recorder.record"]

    @EITHER_PATH
    @pytest.mark.parametrize("source", [AUDIO_OFF, AUDIO_MIC])
    def test_no_other_choice_listens_to_it(self, backend, calls, rect, source):
        backend.set_audio_source(source)
        backend.start(rect, "C:/tmp/out.mp4")

        assert "sound.start" not in calls
        assert session_of(backend).audio_buffer_input is None
        assert backend.take_warning() is None

    @EITHER_PATH
    def test_the_rest_is_handed_over_before_the_recorder_stops(self, backend, calls, rect):
        backend.start(rect, "C:/tmp/out.mp4")
        calls.clear()

        backend.stop()

        assert calls == ["sound.finish", "recorder.stop"]

    @EITHER_PATH
    def test_a_start_that_fails_stops_listening(self, calls, sound, rect):
        backend = windows_backend(
            screen_capture_factory=lambda: FakeScreenCapture(fail_message="no capture"),
            system_sound_factory=lambda: sound,
        )
        backend.set_audio_source(AUDIO_SYSTEM)

        with pytest.raises(RuntimeError, match="no capture"):
            backend.start(rect, "C:/tmp/out.mp4")

        assert calls[-1] == "sound.finish"


class TestWhereItStarts:
    def test_a_whole_screens_sound_starts_with_the_recorder(self, backend, sound):
        before = time.perf_counter()
        backend.start(None, "C:/tmp/out.mp4")

        assert before <= sound.began_at[0] <= time.perf_counter()

    def test_a_regions_starts_with_its_first_frame(self, backend, sound):
        backend.start(REGION, "C:/tmp/out.mp4")
        assert sound.began_at == []

        worker = backend._pipeline.worker
        worker.on_frame(make_frame(100, 100, lambda row, col: 0))
        worker.on_ready_to_send()

        assert len(sound.began_at) == 1


class FussyFrameInput(FakeVideoFrameInput):
    def __init__(self, *answers):
        super().__init__()
        self._answers = list(answers)

    def sendVideoFrame(self, frame):
        super().sendVideoFrame(frame)
        return self._answers.pop(0)


class TestTheFirstFrame:
    def send(self, worker, times=1):
        for _ in range(times):
            worker.on_ready_to_send()
            worker.on_frame(make_frame(4, 4, lambda row, col: 0))

    def test_only_the_first_is_told_of(self):
        told = []
        worker = RegionCropWorker(FakeVideoFrameInput(), QRect(0, 0, 2, 2), told.append)

        self.send(worker, times=3)

        assert len(told) == 1

    def test_one_the_recorder_would_not_take_is_not_the_first(self):
        told = []
        frame_input = FussyFrameInput(False, True)
        worker = RegionCropWorker(frame_input, QRect(0, 0, 2, 2), told.append)

        self.send(worker)
        assert told == []

        self.send(worker)
        assert len(told) == 1

    def test_it_is_when_the_frame_arrived_not_when_it_was_sent(self, monkeypatch):
        told, now = [], [5.0]
        monkeypatch.setattr(
            region_worker, "time", SimpleNamespace(perf_counter=lambda: now[0])
        )
        worker = RegionCropWorker(FakeVideoFrameInput(), QRect(0, 0, 2, 2), told.append)
        worker.on_frame(make_frame(4, 4, lambda row, col: 0))
        now[0] = 9.0
        worker.on_ready_to_send()

        assert told == [5.0]


class TestPausing:
    def frame_at(self, microseconds):
        frame = make_frame(100, 100, lambda row, col: 0)
        frame.setStartTime(microseconds)
        return frame

    def test_a_region_leaves_out_of_the_sound_what_it_left_out_of_the_picture(
        self, backend, calls
    ):
        backend.start(REGION, "C:/tmp/out.mp4")
        worker = backend._pipeline.worker
        worker.on_frame(self.frame_at(1_000_000))
        assert backend.pause() is True
        worker.on_frame(self.frame_at(3_500_000))
        backend.resume()

        assert calls[-1] == ("sound.resume", 2.5)
        assert worker._pause_offset_us == 2_500_000

    def test_a_region_never_pauses_the_recorder_for_it(self, backend, calls):
        backend.start(REGION, "C:/tmp/out.mp4")
        backend.pause()
        backend.resume()

        assert "recorder.pause" not in calls
        assert calls.count("recorder.record") == 1

    def test_a_whole_screen_hands_the_sound_over_before_the_recorder_pauses(
        self, backend, calls
    ):
        backend.start(None, "C:/tmp/out.mp4")
        calls.clear()

        assert backend.pause() is True
        assert calls == ["sound.pause", "sound.flush", "recorder.pause"]

        calls.clear()
        backend.resume()
        assert calls == ["recorder.record", ("sound.resume", None)]

    def test_a_pause_the_recorder_refused_costs_the_sound_nothing(self, backend, calls):
        backend.start(None, "C:/tmp/out.mp4")
        backend._pipeline.recorder._can_pause = False

        assert backend.pause() is False
        assert calls[-1] == ("sound.resume", 0.0)


class TestWarnings:
    def test_what_is_wrong_with_the_sound_is_passed_on(self, backend, sound):
        backend.start(REGION, "C:/tmp/out.mp4")
        sound.warning = "no sound"

        assert backend.take_warning() == "no sound"

    def test_also_once_the_recording_has_stopped(self, backend, sound):
        backend.start(REGION, "C:/tmp/out.mp4")
        backend.stop()
        sound.warning = "no sound"

        assert backend.take_warning() == "no sound"

    def test_but_not_into_the_next_recording(self, backend, sound):
        backend.start(REGION, "C:/tmp/out.mp4")
        backend.stop()
        sound.warning = "no sound"
        backend.set_audio_source(AUDIO_OFF)
        backend.start(REGION, "C:/tmp/out-2.mp4")

        assert backend.take_warning() is None
