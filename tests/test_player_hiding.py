"""Hide sensitive on a recording: which frames are read, how sightings
become spans, and the command in the player. Text recognition and the
decoder are both faked: nothing here reads a real frame or runs OCR."""

from __future__ import annotations

import threading
import time

import pytest
from PySide6.QtCore import QEvent, QObject, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QKeyEvent
from PySide6.QtTest import QTest

from player_support import (  # noqa: F401 - fixtures
    _a_current_ffmpeg, _FakeExporter, _recording, exporting, qapp, windows,
)
from snipux import platform, sensitive
from snipux.player.hiding import scan
from snipux.player.hiding.places import PADDING_PX, places_in, reader
from snipux.player.hiding.sampling import READ_EVERY_S, Sample, Sampler
from snipux.player.hiding.spans import MISSED_FOR_S, PAD_S, covered
from snipux.player.times import FOREVER_S
from snipux.player.trim import TrimState
from snipux.shapes import Redact

WORD = sensitive.RecognizedWord
KEY = QRectF(100, 40, 80, 12)


def _wait_until(condition, timeout_ms: int = 10_000) -> None:
    deadline = time.monotonic() + timeout_ms / 1000
    while not condition():
        assert time.monotonic() < deadline, "waited too long"
        QTest.qWait(1)


def _frame(colour: str = "#808080", spot: str | None = None, size=(320, 180)) -> QImage:
    """A flat frame, with a small square of `spot` in its corner: a change of
    a cell or two, like a word typed."""
    image = QImage(*size, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    if spot is not None:
        for x in range(8):
            for y in range(8):
                image.setPixelColor(x, y, QColor(spot))
    return image


def _password_lines(rect: QRectF = KEY) -> list:
    label = QRectF(rect.x() - 70, rect.y(), 60, rect.height())
    return [[WORD("password:", label), WORD("hunter22", rect)]]


# -- one frame ---------------------------------------------------------------


class TestPlaces:
    def test_a_value_is_padded_and_its_label_left(self):
        [place] = places_in(_password_lines(), sensitive.custom_list(None))

        assert place == KEY.adjusted(-PADDING_PX, -PADDING_PX, PADDING_PX, PADDING_PX)

    def test_a_value_read_twice_is_one_box(self):
        lines = _password_lines() + _password_lines(KEY.translated(2, 1))

        assert len(places_in(lines, sensitive.custom_list(None))) == 1

    def test_a_frame_decoded_at_another_size_lands_on_the_video(self):
        read = reader(lambda image: _password_lines(), sensitive.custom_list(None), QSize(640, 360))

        [place] = read(_frame(size=(320, 180)))

        assert place.x() == pytest.approx(200 - PADDING_PX)
        assert place.width() == pytest.approx(160 + 2 * PADDING_PX)


# -- which frames are read ---------------------------------------------------


class _Recognizer:
    def __init__(self):
        self.reads = 0

    def __call__(self, image: QImage) -> list[QRectF]:
        self.reads += 1
        return [QRectF(KEY)] if image.pixelColor(100, 100) == QColor("#c00000") else []


class TestSampling:
    def test_the_first_frame_is_read(self):
        read = _Recognizer()

        sample = Sampler(read).take(0.0, _frame())

        assert read.reads == 1 and sample.places == ()

    def test_the_same_picture_is_known_without_reading_it(self):
        read = _Recognizer()
        sampler = Sampler(read)
        sampler.take(0.0, _frame("#c00000"))

        later = sampler.take(30.0, _frame("#c00000"))

        assert read.reads == 1
        assert later.places == (KEY,)

    def test_a_small_change_is_read_once_a_second(self):
        read = _Recognizer()
        sampler = Sampler(read)
        sampler.take(0.0, _frame())

        soon = sampler.take(0.25, _frame(spot="#ffffff"))
        later = sampler.take(READ_EVERY_S, _frame(spot="#000000"))

        assert soon.places is None
        assert later.places == ()
        assert read.reads == 2

    def test_a_new_picture_is_read_at_once(self):
        read = _Recognizer()
        sampler = Sampler(read)
        sampler.take(0.0, _frame())

        sample = sampler.take(0.25, _frame("#c00000"))

        assert read.reads == 2 and sample.places == (KEY,)


# -- sightings into spans ----------------------------------------------------


def _samples(*seen) -> list[Sample]:
    """A sample every quarter second: True is the key seen, False known not
    there, None not known."""
    return [
        Sample(i * 0.25, None if each is None else ((QRectF(KEY),) if each else ()))
        for i, each in enumerate(seen)
    ]


class TestSpans:
    def test_sightings_in_a_row_are_one_box_with_one_span(self):
        [found] = covered(_samples(False, False, True, True, True, False, False))

        assert found.rect == KEY
        # From the last frame known without it to the first known without
        # it again, and a little more each way.
        assert found.span == pytest.approx((0.25 - PAD_S, 1.25 + PAD_S))

    def test_a_frame_not_read_is_covered_too(self):
        [found] = covered(_samples(False, None, None, True, None, False))

        assert found.span == pytest.approx((0.0, 1.25 + PAD_S))

    def test_a_read_that_missed_it_does_not_split_it(self):
        [found] = covered(_samples(False, True, True, False, True, True, False))

        assert found.span == pytest.approx((0.0, 1.5 + PAD_S))

    def test_gone_for_longer_it_is_two(self):
        gone = int(MISSED_FOR_S / 0.25) + 2
        first, second = covered(_samples(True, *([False] * gone), True, False))

        assert first.span[1] == pytest.approx(0.25 + PAD_S)
        assert second.span[0] == pytest.approx((gone) * 0.25 - PAD_S)

    def test_jitter_is_the_same_place_and_the_box_covers_all_of_it(self):
        samples = [
            Sample(0.0, (QRectF(KEY),)),
            Sample(0.25, (KEY.translated(3, 1),)),
            Sample(0.5, ()),
        ]

        [found] = covered(samples)

        assert found.rect == KEY.united(KEY.translated(3, 1))

    def test_somewhere_else_is_something_else(self):
        samples = [Sample(0.0, (QRectF(KEY),)), Sample(0.25, (KEY.translated(0, 200),))]

        assert len(covered(samples)) == 2

    def test_on_from_first_to_last_is_on_all_the_time(self):
        [found] = covered(_samples(True, True, True))

        assert found.span is None

    def test_on_at_the_end_lasts_to_the_end(self):
        [found] = covered(_samples(False, False, True))

        assert found.span == pytest.approx((0.25 - PAD_S, FOREVER_S))

    def test_nothing_seen_is_nothing(self):
        assert covered(_samples(False, None, False)) == []


# -- the decoder -------------------------------------------------------------


class TestPace:
    def test_it_waits_for_the_reads_without_slowing_down(self, tmp_path):
        calls = []
        player = type(
            "P", (),
            {
                "pause": lambda s: calls.append("pause"),
                "play": lambda s: calls.append("play"),
                "setPlaybackRate": lambda s, rate: calls.append(rate),
            },
        )()
        checking = scan.SensitiveScan(
            tmp_path / "in.webm", TrimState(duration=10.0, end=10.0), lambda image: []
        )
        checking._source.player = player

        checking._outstanding = checking._HOLD_AT
        checking._source.keep_pace()
        checking._outstanding = 0
        checking._source.keep_pace()

        assert calls == ["pause", "play"]
        checking.deleteLater()


# -- in the player -----------------------------------------------------------


class _FakeFrames(QObject):
    """Stands in for `FrameSource`: hands over `frames` -- (seconds, image)
    -- when played, all at once, as a fast decoder would."""

    frames: list = []
    loaded = Signal()
    arrived = Signal()
    failed = Signal(str)

    def __init__(
        self, path, kept, *, behind, wants, hold_at, go_on_at, slows_down=True, parent=None
    ):
        super().__init__(parent)
        self._wants = wants
        self.player = None
        self.pending: list = []
        self.ended = False
        self.stopped = False

    def open(self) -> None:
        self.player = object()
        self.loaded.emit()

    def play(self) -> None:
        for position, image in type(self).frames:
            if self._wants(position):
                self.pending.append((position, image))
        self.ended = True
        self.arrived.emit()

    def keep_pace(self) -> None:
        pass

    def stop(self) -> None:
        self.stopped = True


class _Reader:
    """Replaces the platform's text recognition."""

    def __init__(self):
        self.available = True
        self.calls = 0
        self.fail_with: str | None = None
        self.hold: threading.Event | None = None

    def __call__(self, image: QImage) -> list:
        self.calls += 1
        if self.hold is not None:
            self.hold.wait(5)
        if self.fail_with is not None:
            raise sensitive.RecognitionFailed(self.fail_with)
        colour = image.pixelColor(160, 90)
        if colour == QColor("#c00000"):
            return _password_lines()
        if colour == QColor("#0000c0"):
            return _password_lines(KEY.translated(0, 100))
        return []


@pytest.fixture
def recognizer(monkeypatch):
    state = _Reader()
    current = platform.current
    monkeypatch.setattr(current, "recognizes_text", lambda: state.available)
    monkeypatch.setattr(
        current, "text_recognition_unavailable_reason",
        lambda: "" if state.available else "Install tesseract to use this",
    )
    monkeypatch.setattr(current, "recognize_text", state)
    monkeypatch.setattr(scan, "FrameSource", _FakeFrames)
    # Grey, then the password on screen from 2 s to 4 s, then grey: ten
    # frames a second.
    _FakeFrames.frames = [
        (i / 10, _frame("#c00000" if 20 <= i < 40 else "#808080")) for i in range(60)
    ]
    return state


@pytest.fixture
def window(windows, tmp_path, recognizer):  # noqa: F811
    window = windows(_recording(tmp_path))
    # The file is empty, and Qt says so whenever it gets round to it: over
    # whatever the footer is saying then, which is what these tests read.
    window.playback.failed.disconnect()
    window.state.duration = window.state.end = 6.0
    window.canvas.set_source_size(QSize(320, 180))
    return window


def _check(window) -> None:
    window.panel.hide_button.clicked.emit()
    _wait_until(lambda: not window.hiding.busy)


def _hidden(window) -> list[Redact]:
    return [mark for mark in window.edit.store.marks if isinstance(mark, Redact)]


class TestInThePlayer:
    def test_the_password_is_covered_while_it_is_on_screen(self, window):
        _check(window)

        [box] = _hidden(window)
        assert QRectF(box.start, box.end) == KEY.adjusted(
            -PADDING_PX, -PADDING_PX, PADDING_PX, PADDING_PX
        )
        start, end = box.span
        assert 1.5 <= start < 2.0
        assert 3.9 < end <= 4.5
        assert "Hid 1 item" in window.status.label.text()

    def test_only_what_changed_is_read(self, window, recognizer):
        _check(window)

        # Grey, the password, grey again: three pictures.
        assert recognizer.calls == 3

    def test_one_undo_takes_it_all_away(self, window):
        # Shown in one place, and then in another.
        _FakeFrames.frames = [
            (i / 10, _frame("#c00000" if i < 20 else "#0000c0" if i < 40 else "#808080"))
            for i in range(60)
        ]
        _check(window)
        assert len(_hidden(window)) == 2

        window.edit.store.undo()

        assert _hidden(window) == []

    def test_checking_again_adds_nothing_twice(self, window):
        _check(window)
        _check(window)

        assert len(_hidden(window)) == 1
        # The label elides to the room it has, which depends on the font.
        assert "hidden already" in window.status._message

    def test_nothing_sensitive(self, window):
        _FakeFrames.frames = [(i / 10, _frame()) for i in range(20)]

        _check(window)

        assert _hidden(window) == []
        assert window.status.label.text() == "Nothing sensitive found"

    def test_it_exports_as_any_other_mark(self, window, exporting):  # noqa: F811
        _check(window)

        window.exporting.run()

        [box] = [mark for mark in _FakeExporter.made[0].marks if isinstance(mark, Redact)]
        assert box.span == _hidden(window)[0].span

    def test_nothing_is_exported_or_copied_while_it_checks(self, window, recognizer, exporting):  # noqa: F811
        recognizer.hold = threading.Event()
        window.panel.hide_button.clicked.emit()

        window.exporting.run()
        window.exporting.copy_file()
        recognizer.hold.set()

        assert _FakeExporter.made == [] and exporting == []
        assert "Wait for the check" in window.status.label.text()
        _wait_until(lambda: not window.hiding.busy)

    def test_a_failed_read_hides_nothing_and_says_so(self, window, recognizer):
        recognizer.fail_with = "text recognition took longer than 5 seconds"

        _check(window)

        assert _hidden(window) == []
        assert window.status.label.toolTip() == (
            "Sensitive text was not hidden: text recognition took longer than 5 seconds"
        )

    def test_it_can_be_stopped(self, window, recognizer):
        recognizer.hold = threading.Event()
        window.panel.hide_button.clicked.emit()
        assert window.status.label.text() == "Checking for sensitive text… 0%"
        _wait_until(lambda: recognizer.calls == 1)
        assert window.hiding.busy
        assert window.panel.hide_button._text == "Stop checking"

        window.panel.hide_button.clicked.emit()
        recognizer.hold.set()
        QTest.qWait(50)

        assert not window.hiding.busy
        assert _hidden(window) == []
        assert window.status.label.text() == "Stopped checking. Nothing was hidden"
        assert window.panel.hide_button._text == "Hide sensitive"
        assert recognizer.calls == 1

    def test_escape_stops_it_too(self, window, recognizer):
        recognizer.hold = threading.Event()
        window.panel.hide_button.clicked.emit()
        _wait_until(lambda: recognizer.calls == 1)

        window.keyPressEvent(
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
        )
        recognizer.hold.set()
        QTest.qWait(50)

        assert not window.hiding.busy and _hidden(window) == []

    def test_without_recognition_it_is_greyed_and_says_why(self, windows, tmp_path, recognizer):  # noqa: F811
        recognizer.available = False
        window = windows(_recording(tmp_path))
        window.playback.failed.disconnect()
        window.state.duration = window.state.end = 6.0

        button = window.panel.hide_button
        assert button._muted
        assert button.toolTip() == "Install tesseract to use this"
        button.clicked.emit()
        assert not window.hiding.busy
        assert "Install tesseract to use this" in window.status.label.toolTip()
        assert recognizer.calls == 0
