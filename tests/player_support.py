"""What the player's tests share."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QObject, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent
from PySide6.QtMultimedia import QMediaRecorder
from PySide6.QtWidgets import QApplication

from snipux import output
from snipux.design import tokens
from snipux.player import PlayerWindow, TrimState
from snipux.player import exporting as exporting_module
from snipux.player import menus
from snipux.player.export import formats, systemffmpeg
from snipux.player.rail import TimelineRail


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


@pytest.fixture(autouse=True)
def _a_current_ffmpeg(monkeypatch):
    """Which ffmpeg is asked its version is a path in these tests, and this
    machine may well have a real one there."""
    systemffmpeg.constant_rate_flag.cache_clear()
    monkeypatch.setattr(
        systemffmpeg, "ffmpeg_says_it_is", lambda binary: "ffmpeg version 7.1"
    )
    yield
    systemffmpeg.constant_rate_flag.cache_clear()


@pytest.fixture
def rail():
    state = TrimState(duration=27.4, start=2.6, end=22.8, position=4.2)
    widget = TimelineRail(state)
    widget.resize(940, tokens.PlayerMetric.RAIL_H)
    widget.sync()
    return widget


def _recording(folder: Path, name: str = "clip.webm") -> Path:
    # Never played: these tests are about which file the window holds,
    # and a real decode would make them depend on this machine's codecs.
    path = folder / name
    path.write_bytes(b"")
    return path


@pytest.fixture
def windows():
    opened = []

    def make(*args, **kwargs):
        window = PlayerWindow(*args, **kwargs)
        opened.append(window)
        return window

    yield make
    for window in opened:
        # A window left with an unexported trim asks before closing, and
        # there is nobody here to answer.
        window.opening.confirm_discard = lambda: True
        window.close()


class _Recorder:
    def __init__(self):
        self.stopped = False
        self.state = QMediaRecorder.RecorderState.RecordingState

    def record(self):
        pass

    def stop(self):
        self.stopped = True

    def recorderState(self):  # noqa: N802 - Qt spelling
        return self.state

    def setVideoResolution(self, size):  # noqa: N802 - Qt spelling
        pass


class _Input:
    """A video input that takes frames only while `open`."""

    def __init__(self):
        self.open = True
        self.sent = []

    def sendVideoFrame(self, frame):  # noqa: N802 - Qt spelling
        if self.open:
            self.sent.append(frame.startTime())
        return self.open


def _mark(kind, start=(10, 10), end=(40, 30), **kwargs):
    return kind(
        colour=QColor("#ff0000"), stroke_width=4,
        start=QPointF(*start), end=QPointF(*end), **kwargs,
    )


def _picture(colour="#202020", width=100, height=60):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    return image


def _drag_to(point: QPointF) -> QMouseEvent:
    # QTest's own move reports no button held.
    return QMouseEvent(
        QEvent.Type.MouseMove, point, point, Qt.MouseButton.NoButton,
        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
    )


class _FakeExporter(QObject):
    """Stands in for `FfmpegExporter`: records what it was asked to write
    and, on `start()`, writes a file there and says so. No ffmpeg runs."""

    progressed = Signal(float)
    finished = Signal(str)
    failed = Signal(str)
    made: list = []
    fail_with: str | None = None
    # Held until the test calls `finish()`, as a real one is for seconds.
    slow = False
    cancelled = False

    def __init__(
        self, source, destination, state, format_id,
        *, muted, binary, fps, marks=(), size=None, has_sound=True, crop=None, views=None,
        tracks=None, quality="balanced", parent=None,
    ):
        super().__init__(parent)
        self.marks, self.size = list(marks), size
        self.source, self.destination = source, destination
        self.format_id, self.muted = format_id, muted
        self.range = (state.start, state.end)
        self.gaps, self.crop, self.views = state.gaps, crop, views
        self.tracks, self.quality = tracks, quality
        type(self).made.append(self)

    def start(self) -> None:
        if type(self).fail_with is not None:
            self.failed.emit(type(self).fail_with)
            return
        if not type(self).slow:
            self.finish()

    def finish(self) -> None:
        self.destination.write_bytes(b"exported")
        self.finished.emit(str(self.destination))

    def cancel(self) -> None:
        self.cancelled = True


def _made_apart(job, parent=None):
    """Stands in for `ApartExport`: no other process is started."""
    return _FakeExporter(
        job.source, job.destination, job.state, job.format_id,
        muted=job.muted, binary="", fps=30, quality=job.quality, parent=parent, **job.edit,
    )


def _system_ffmpeg_is(monkeypatch, binary) -> None:
    """For everything that asks."""
    for asker in (exporting_module, menus, formats):
        monkeypatch.setattr(asker, "system_ffmpeg", lambda: binary)


@pytest.fixture
def exporting(monkeypatch):
    """A system ffmpeg that is "there", with `_FakeExporter` behind it."""
    _FakeExporter.made = []
    _FakeExporter.fail_with = None
    _FakeExporter.slow = False
    _system_ffmpeg_is(monkeypatch, "/usr/bin/ffmpeg")
    monkeypatch.setattr(exporting_module, "FfmpegExporter", _FakeExporter)
    monkeypatch.setattr(exporting_module, "ApartExport", _made_apart)
    copied = []
    monkeypatch.setattr(output, "copy_file_to_clipboard", copied.append)
    return copied
