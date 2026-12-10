"""The recording bar's level meter: the microphone is read only while a
recording with it runs, and never kept. No test opens a real one."""

from array import array

import pytest
from PySide6.QtCore import QByteArray

from app_support import (  # noqa: F401 - fixtures
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    make_controller,
    qapp,
)
from snipux import platform, setup_desktop
from snipux.app.recorder import level
from test_app_recording_ready import REGION, _armed, _controller


class FakeSource:
    def __init__(self):
        self.stopped = False

    def stop(self):
        self.stopped = True


class FakeStream:
    def __init__(self, samples):
        self.samples = samples

    def readAll(self):
        return QByteArray(self.samples)


def _loud() -> bytes:
    return array("h", [32767, -32768] * 50).tobytes()


@pytest.fixture
def opened(monkeypatch):
    """Every (device, source) opened."""
    found = []

    def fake_open(device_id):
        source = FakeSource()
        found.append((device_id, source))
        return source, FakeStream(_loud()), "h"

    monkeypatch.setattr(level, "_open", fake_open)
    return found


class TestHowLoud:
    def test_silence_is_nothing(self):
        assert level.level_of(bytes(200), "h") == 0.0

    def test_full_scale_is_everything(self):
        assert level.level_of(_loud(), "h") == pytest.approx(1.0)

    def test_quieter_is_less(self):
        half = array("h", [3000] * 100).tobytes()

        assert 0.0 < level.level_of(half, "h") < 1.0

    @pytest.mark.parametrize("kind, silence", [("B", 128), ("i", 0), ("f", 0.0)])
    def test_the_other_sample_types(self, kind, silence):
        assert level.level_of(array(kind, [silence] * 20).tobytes(), kind) == 0.0

    def test_half_a_sample_at_the_end_is_left_alone(self):
        assert level.level_of(_loud() + b"\x01", "h") == pytest.approx(1.0)

    def test_nothing_heard_is_nothing(self):
        assert level.level_of(b"", "h") == 0.0


class TestMicLevel:
    def test_it_keeps_only_the_last_few_readings(self, opened):
        meter = level.MicLevel()
        said = []
        meter.changed.connect(said.append)
        meter.start("")

        for _ in range(level.READINGS + 3):
            meter.read()

        assert len(said[-1]) == level.READINGS
        meter.stop()

    def test_stopping_closes_the_microphone(self, opened):
        meter = level.MicLevel()
        meter.start("")

        meter.stop()

        assert opened[0][1].stopped
        assert not meter.is_listening

    @pytest.mark.parametrize("failure", [None, RuntimeError("busy")])
    def test_a_microphone_that_cannot_be_read_is_flat(self, monkeypatch, failure):
        def fake_open(device_id):
            if failure:
                raise failure
            return None

        monkeypatch.setattr(level, "_open", fake_open)
        meter = level.MicLevel()
        said = []
        meter.changed.connect(said.append)

        meter.start("")

        assert said == [None]
        assert not meter.is_listening


class TestOnARecording:
    @pytest.fixture(autouse=True)
    def _sound(self, monkeypatch):
        monkeypatch.setattr(
            platform.current, "audio_source_unavailable_reason", lambda source: ""
        )

    def test_it_listens_while_the_microphone_is_recorded(
        self, make_controller, monkeypatch, opened
    ):
        setup_desktop.save_recording_audio("mic")
        controller, _backend = _controller(make_controller, monkeypatch)
        _armed(controller, REGION).record.click()
        meter = controller.recording.live.level

        meter.read()

        assert controller.recording.bar.widget.meter.levels == [pytest.approx(1.0)]
        controller.recording.stop()
        assert opened[0][1].stopped

    def test_without_the_microphone_it_is_never_opened(
        self, make_controller, monkeypatch, opened
    ):
        setup_desktop.save_recording_audio("off")
        controller, _backend = _controller(make_controller, monkeypatch)

        _armed(controller, REGION).record.click()

        assert opened == []
        assert controller.recording.bar.widget.meter.levels is None
        controller.recording.stop()
