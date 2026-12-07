"""Cut silence: finding the quiet against the recording's own loudness, from
buffers a fake decoder hands over, and cutting it as one step."""

from __future__ import annotations

from array import array
from pathlib import Path

import pytest
from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from player_support import (
    _a_current_ffmpeg,  # noqa: F401 - a fixture
    _picture,
    _recording,
    exporting,  # noqa: F401 - a fixture
    qapp,  # noqa: F401 - a fixture
    windows,  # noqa: F401 - a fixture
)

from snipux.player.silence.finding import Loudness, quiet_runs, silences, threshold
from snipux.player.silence.levels import WINDOW_S, LoudnessProbe

_RATE = 8000


def _sound(*parts: tuple[float, float]) -> array:
    """(seconds, how loud) after each other: a square wave of that height,
    whose RMS is the height."""
    samples = array("f")
    for seconds, height in parts:
        samples.extend(height if n % 2 else -height for n in range(round(seconds * _RATE)))
    return samples


class _Buffer:
    def __init__(self, samples: array, starts_us: int):
        self._data, self._starts = samples.tobytes(), starts_us

    def constData(self):  # noqa: N802 - Qt spelling
        data = self._data
        return type("V", (), {"asstring": lambda _self, _count: data})()

    def byteCount(self):  # noqa: N802 - Qt spelling
        return len(self._data)

    def startTime(self):  # noqa: N802 - Qt spelling
        return self._starts


class _Decoder(QObject):
    """Hands over `samples` in buffers of an awkward size, as a real one
    does, whose edges fall inside a window."""

    bufferReady = pyqtSignal()
    finished = pyqtSignal()
    error = pyqtSignal()

    def __init__(self, samples: array, *, fails=False):
        super().__init__()
        self._buffers = [
            _Buffer(samples[at:at + 1234], round(at / _RATE * 1_000_000))
            for at in range(0, len(samples), 1234)
        ]
        self._fails = fails
        self.stopped = False

    def start(self):
        if self._fails:
            self.error.emit()
            return
        while self._buffers:
            self.bufferReady.emit()
        self.finished.emit()

    def bufferAvailable(self):  # noqa: N802 - Qt spelling
        return bool(self._buffers)

    def read(self):
        return self._buffers.pop(0)

    def stop(self):
        self.stopped = True

    def errorString(self):  # noqa: N802 - Qt spelling
        return "no decoder for that"


def _heard(samples: array) -> Loudness:
    probe = LoudnessProbe(Path("/none.mp4"), make_decoder=lambda _path, _parent: _Decoder(samples))
    heard = []
    probe.ready.connect(heard.append)
    probe.start()
    return heard[0]


class TestListening:
    def test_a_level_for_every_window(self):
        loudness = _heard(_sound((1.0, 0.5)))

        assert len(loudness.levels_db) == round(1.0 / WINDOW_S)
        assert loudness.levels_db[10] == pytest.approx(-6.02, abs=0.01)

    def test_a_decoder_that_fails_says_so(self):
        probe = LoudnessProbe(
            Path("/none.mp4"), make_decoder=lambda _p, _o: _Decoder(array("f"), fails=True)
        )
        failed = []
        probe.failed.connect(failed.append)

        probe.start()

        assert failed == ["no decoder for that"]

    def test_no_sound_at_all_has_no_levels(self):
        assert not _heard(array("f")).has_sound


class TestFindingIt:
    def test_a_long_pause_is_cut_short_of_its_edges(self):
        loudness = _heard(_sound((1, 0.3), (3, 0.001), (1, 0.3), (1, 0.001), (1, 0.3)))

        assert quiet_runs(loudness) == [pytest.approx((1.0, 4.0))]
        # The one-second pause is a pause, not a silence.
        assert silences(loudness, 7.0) == [pytest.approx((1.25, 3.75))]

    def test_quiet_is_against_the_recordings_own_loudness(self):
        # Spoken far from the microphone: the voice is where another
        # recording's silence would be.
        quiet = _heard(_sound((1, 0.01), (2, 0.00005), (1, 0.01)))

        assert silences(quiet, 4.0) == [pytest.approx((1.25, 2.75))]

    def test_a_noisy_room_is_still_silent_between_the_words(self):
        noisy = _heard(_sound((1, 0.3), (2, 0.05), (1, 0.3), (3, 0.05)))

        assert threshold(noisy.levels_db) > -26.1
        assert silences(noisy, 7.0) == [pytest.approx((1.25, 2.75)), pytest.approx((4.25, 7.0))]

    def test_loud_all_the_way_through_has_none(self):
        # Music: it gets softer, but never quiet.
        music = _heard(_sound((2, 0.3), (2, 0.15), (2, 0.3)))

        assert silences(music, 6.0) == []

    def test_silence_at_either_end_is_cut_to_the_end(self):
        loudness = _heard(_sound((2, 0.0), (1, 0.3), (2, 0.0)))

        assert silences(loudness, 5.0) == [pytest.approx((0.0, 1.75)), pytest.approx((3.25, 5.0))]

    def test_nothing_but_hiss_is_silent_throughout(self):
        assert _heard(_sound((3, 0.0001))).is_silent_throughout


class TestCuttingIt:
    SOUND = staticmethod(lambda: _sound(
        (1, 0.3), (3.5, 0.0005), (1.5, 0.3), (2.5, 0.0005), (1.5, 0.3)
    ))

    @pytest.fixture
    def window(self, windows, tmp_path, exporting):
        window = windows(_recording(tmp_path, "clip.mp4"))
        window.playback.player.errorOccurred.disconnect()
        window.resize(1000, 700)
        window.show()
        window.state.duration = window.state.end = 10.0
        window.canvas.set_frame(_picture(), 0.0)
        QApplication.processEvents()
        return window

    @staticmethod
    def _with_sound(window, samples):
        window.playback.has_sound = lambda: True
        made = []

        def probe(path, parent):
            made.append(path)
            return LoudnessProbe(path, parent, make_decoder=lambda _p, _o: _Decoder(samples))

        window.silence._make_probe = probe
        return made

    def test_each_silence_is_a_cut_and_it_says_how_many(self, window):
        self._with_sound(window, self.SOUND())

        window.silence.run()

        assert window.state.cuts == [
            pytest.approx((1.25, 4.25)), pytest.approx((6.25, 8.25)),
        ]
        assert window.status.label.text() == "Cut 2 silences (5 s)"
        assert not window.edit.saved

    def test_one_undo_puts_them_all_back(self, window):
        self._with_sound(window, self.SOUND())
        window.silence.run()

        QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)

        assert window.state.cuts == []
        QTest.keyClick(window, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
        assert len(window.state.cuts) == 2

    def test_asked_again_it_does_not_decode_again(self, window):
        made = self._with_sound(window, self.SOUND())
        window.silence.run()
        window.trimming.reset()

        window.silence.run()

        assert len(made) == 1
        assert len(window.state.cuts) == 2

    def test_none_found_says_so(self, window):
        self._with_sound(window, _sound((10, 0.3)))

        window.silence.run()

        assert window.state.cuts == []
        assert window.status.label.text() == "No silence found"

    def test_only_what_is_kept_is_looked_at(self, window):
        self._with_sound(window, self.SOUND())
        window.state.start = 5.0

        window.silence.run()

        assert window.state.cuts == [pytest.approx((6.25, 8.25))]
        assert window.status.label.text() == "Cut 1 silence (2 s)"

    def test_without_sound_it_is_greyed_and_says_why(self, window):
        window.playback.has_sound = lambda: False

        window.shortening.shorten()

        rows = window.menus.menu._rows
        assert rows[1][1] == "Cut silence"
        assert rows[1][4] == "This recording has no sound"
        window.menus.close()
        window.silence.run()
        assert window.status.label.text() == "This recording has no sound"

    def test_shorten_offers_it(self, window):
        self._with_sound(window, self.SOUND())

        window.shortening.shorten()
        window.menus.menu.chosen.emit("silence")

        assert len(window.state.cuts) == 2
