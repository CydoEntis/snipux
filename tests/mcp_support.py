"""Stand-ins the MCP server's tests share: a desktop of fake screens, a capture
backend that hands back a frame the test drew, and a recorder that records
nothing. No test here reaches a real screen, OCR engine or recorder."""

from __future__ import annotations

import base64
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPointF, QRect, QRectF, QSizeF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from snipux.capture import BackendRegistry, CaptureBackend, Frame
from snipux.capture import screens as capture_screens
from snipux.mcp.tools import Cutter, EditorDoor, Machine, Resident, build_toolbox
from snipux.recording import RecorderRegistry, RecordingBackend


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


class FakeScreen:
    def __init__(self, geometry: QRect, ratio: float = 1.0, name: str = "FAKE-1"):
        self._geometry = geometry
        self._ratio = ratio
        self._name = name

    def geometry(self) -> QRect:
        return self._geometry

    def devicePixelRatio(self) -> float:
        return self._ratio

    def name(self) -> str:
        return self._name


# A 1.0 screen on the left and a 2.0 one to its right, so a mistake between
# logical and physical pixels cannot pass by having the two agree.
LEFT = FakeScreen(QRect(0, 0, 400, 300), 1.0, "LEFT")
RIGHT = FakeScreen(QRect(400, 0, 400, 300), 2.0, "RIGHT")


@pytest.fixture
def two_screens(monkeypatch):
    monkeypatch.setattr(capture_screens, "all_screens", lambda: [LEFT, RIGHT])
    return [LEFT, RIGHT]


def desktop_frame() -> Frame:
    """The two screens above as one frame at the denser one's scale: 1600x600
    pixels over 800x300 logical. Every 4 logical pixels across is a stripe
    whose red is its number, so a crop says where it was cut from: logical x
    is under red x // 4."""
    image = QImage(1600, 600, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    for stripe in range(200):
        painter.fillRect(stripe * 8, 0, 8, 600, QColor(stripe, 0, 0))
    painter.end()
    return Frame(image, QPointF(0, 0), QSizeF(800, 300))


class FakeCapture(CaptureBackend):
    def __init__(self, frame: Frame):
        self.frame = frame
        self.grabs = 0

    def name(self) -> str:
        return "fake"

    def is_available(self) -> bool:
        return True

    def capture(self) -> Frame:
        self.grabs += 1
        return self.frame


class FakeWindows:
    """A geometry provider that knows the windows it was given."""

    def __init__(self, windows, available=True):
        self._windows = windows
        self._available = available

    def is_available(self) -> bool:
        return self._available

    def list_windows(self):
        return self._windows


class FakeRecorder(RecordingBackend):
    extension = "mp4"
    mixes_sound = False

    def __init__(self, running=True, warning=None, fail_stop=None):
        self.started = []
        self.stopped = 0
        self._running = running
        self._warning = warning
        self._fail_stop = fail_stop

    def name(self) -> str:
        return "fake-recorder"

    def is_available(self) -> bool:
        return True

    def start(self, rect, path):
        self.started.append((rect, path, self.audio_source, self.options))
        with open(path, "wb") as file:
            file.write(b"\0" * 2_000_000)
        return path

    def stop(self) -> None:
        self.stopped += 1
        if self._fail_stop is not None:
            raise self._fail_stop

    def is_running(self) -> bool:
        return self._running

    def take_warning(self):
        warning, self._warning = self._warning, None
        return warning


class FakeSystem:
    """The parts of `platform.current` the tools ask."""

    def __init__(self, *, reads=True, words=(), unavailable_sound=()):
        self._reads = reads
        self._words = list(words)
        self._unavailable_sound = unavailable_sound
        self.read_images = []

    def recognizes_text(self) -> bool:
        return self._reads

    def text_recognition_unavailable_reason(self) -> str:
        return "" if self._reads else "Install tesseract to read text."

    def recognize_text(self, image):
        self.read_images.append(image)
        return self._words

    def audio_source_unavailable_reason(self, source: str) -> str:
        return "No microphone." if source in self._unavailable_sound else ""

    def recording_extension(self) -> str:
        return "mp4"


def machine(*, frame=None, windows=None, recorder=None, system=None, waited=None) -> Machine:
    return Machine(
        system=system or FakeSystem(),
        capture_registry=BackendRegistry([FakeCapture(frame or desktop_frame())]),
        geometry=windows if windows is not None else FakeWindows([], available=False),
        recorder_registry=RecorderRegistry([recorder or FakeRecorder()]),
        wait=(lambda seconds: waited.append(seconds)) if waited is not None else (lambda s: None),
    )


def call(toolbox, name: str, **arguments) -> dict:
    return toolbox.call(name, arguments)


def _never(*_arguments):
    raise AssertionError("a test reached a real Snipux")


# Neither a running Snipux nor a new one, unless a test brings its own door
# or resident; and no recording decoded or encoded, unless its own cutter.
NO_DOOR = EditorDoor(send=_never, find_launcher=_never, start=_never)
NO_RESIDENT = Resident(transport=_never, find_launcher=_never, start=_never, wait=_never)
NO_CUTTER = Cutter(read=_never, exporter=_never, ffmpeg=_never)


def tools(door=NO_DOOR, resident=NO_RESIDENT, cutter=NO_CUTTER, screen=True, **fakes):
    return build_toolbox(machine(**fakes), door, resident, cutter, screen=screen)


def picture_in(result: dict) -> QImage:
    block = next(block for block in result["content"] if block["type"] == "image")
    assert block["mimeType"] == "image/png"
    return QImage.fromData(base64.b64decode(block["data"]), "PNG")


def words_in(result: dict) -> str:
    return " ".join(block["text"] for block in result["content"] if block["type"] == "text")


def solid_picture(path, width=200, height=100, colour="#ffffff"):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    image.save(str(path))
    return path


def word(text: str, x: float, y: float, width: float = 40, height: float = 10):
    return SimpleNamespace(text=text, image_rect=QRectF(x, y, width, height))

