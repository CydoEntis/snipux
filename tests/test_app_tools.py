"""Copying text off the screen and measuring it, from being asked for."""

from __future__ import annotations

import time
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QEvent, QPointF, QPoint, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent, QMouseEvent, QPainter, QWheelEvent
from PySide6.QtTest import QTest

from app_support import (
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    make_controller,
    make_transport_state,
    qapp,
)
from capture_fakes import FakeBackend
from qr_encoder import drawn, encoded
from snipux import handoff, output, platform, sensitive, setup_desktop
from snipux.app import commands
from snipux.app.tools import Measuring, TextCopy, ToolScreen
from snipux.app.transport import Delivery
from snipux.capture import BackendRegistry, Frame
from snipux.frozen import FrozenDesk
from snipux.measure import MeasureWindow
from snipux.measure.extent import extent
from snipux.sensitive import RecognizedWord

LEFT = Qt.MouseButton.LeftButton
DESK = QRectF(0, 0, 400, 300)


def page(colour="#ffffff", size=(400, 300)) -> QImage:
    image = QImage(*size, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    return image


def frame_of(image: QImage, size=(400, 300), origin=(0, 0)) -> Frame:
    return Frame(
        image=image, logical_origin=QPointF(*origin), logical_size=QSizeF(*size)
    )


class Screens:
    def __init__(self, *geometries):
        self._geometries = list(geometries) or [DESK]

    def geometries(self):
        return self._geometries


@pytest.fixture
def notices():
    return Mock()


@pytest.fixture
def clipboard(monkeypatch):
    copied = []
    monkeypatch.setattr(output, "copy_text_to_clipboard", copied.append)
    return copied


def screen_of(image: QImage, notices) -> ToolScreen:
    registry = Mock(capture=Mock(return_value=frame_of(image)))
    return ToolScreen(registry, Screens(), notices)


_started = []


def start(tool) -> None:
    """Held, as the controller does: a signal does not keep what it is for."""
    _started.append(tool)
    tool.start()


@pytest.fixture(autouse=True)
def let_go():
    yield
    _started.clear()


def mouse(window, kind, at, button=LEFT, buttons=None) -> None:
    handler = {
        "press": window.mousePressEvent, "move": window.mouseMoveEvent,
        "release": window.mouseReleaseEvent,
    }[kind]
    event = {
        "press": QEvent.Type.MouseButtonPress, "move": QEvent.Type.MouseMove,
        "release": QEvent.Type.MouseButtonRelease,
    }[kind]
    held = (button if kind != "release" else Qt.MouseButton.NoButton) if buttons is None else buttons
    handler(QMouseEvent(
        event, QPointF(*at), QPointF(*at), button, held, Qt.KeyboardModifier.NoModifier
    ))


def drag(window, start, end) -> None:
    mouse(window, "press", start)
    mouse(window, "move", end)
    mouse(window, "release", end)


def wait_for(condition) -> None:
    until = time.monotonic() + 5
    while not condition() and time.monotonic() < until:
        QTest.qWait(5)
    assert condition()


class TestCopyingText:
    @pytest.fixture
    def words(self, monkeypatch):
        seen = []

        def recognise(image):
            seen.append(image.size())
            return [
                [RecognizedWord("hello", QRectF()), RecognizedWord("there", QRectF())],
                [RecognizedWord("you", QRectF())],
            ]

        monkeypatch.setattr(platform.current, "recognizes_text", lambda: True)
        monkeypatch.setattr(platform.current, "recognize_text", recognise)
        return seen

    @pytest.fixture
    def screen(self, notices):
        screen = screen_of(page(), notices)
        yield screen
        screen.close()

    def test_the_words_in_a_box_are_copied_line_by_line(
        self, screen, notices, clipboard, words
    ):
        start(TextCopy(screen, notices))
        drag(screen.desk.windows[0], (50, 40), (250, 140))
        wait_for(lambda: clipboard)

        assert clipboard == ["hello there\nyou"]
        assert not screen.is_open
        notices.confirm.assert_called_once_with("Copied: hello there you")

    def test_small_print_is_enlarged_to_be_read(self, screen, notices, clipboard, words):
        start(TextCopy(screen, notices))
        drag(screen.desk.windows[0], (50, 40), (250, 140))
        wait_for(lambda: clipboard)

        assert (words[0].width(), words[0].height()) == (400, 200)

    def test_a_qr_code_is_read_with_nothing_to_read_words_with(
        self, notices, clipboard, monkeypatch
    ):
        monkeypatch.setattr(platform.current, "recognizes_text", lambda: False)
        image = page()
        painter = QPainter(image)
        painter.drawImage(50, 20, drawn(encoded("https://example.com", 2), 5))
        painter.end()
        screen = screen_of(image, notices)
        start(TextCopy(screen, notices))
        assert "Only QR codes" in screen.desk.windows[0]._said

        drag(screen.desk.windows[0], (0, 0), (399, 299))
        wait_for(lambda: clipboard)

        assert clipboard == ["https://example.com"]

    @pytest.mark.parametrize("answer, said", [
        ([], "No words found"),
        (sensitive.RecognitionFailed("it timed out"), "it timed out"),
        (OSError("?"), "could not be read"),
    ])
    def test_another_box_can_be_tried(
        self, screen, notices, clipboard, words, monkeypatch, answer, said
    ):
        def recognise(_image):
            if isinstance(answer, Exception):
                raise answer
            return answer

        monkeypatch.setattr(platform.current, "recognize_text", recognise)
        start(TextCopy(screen, notices))
        window = screen.desk.windows[0]
        drag(window, (50, 40), (250, 140))
        wait_for(lambda: said in window._said)

        assert screen.is_open and not clipboard

    def test_a_click_is_not_a_box(self, screen, notices, words):
        start(TextCopy(screen, notices))
        drag(screen.desk.windows[0], (50, 40), (51, 41))

        assert screen.desk.windows[0]._said.startswith("Drag")

    def test_escape_while_it_is_read_copies_nothing(self, screen, notices, clipboard, words):
        copying = TextCopy(screen, notices)
        copying.start()
        window = screen.desk.windows[0]
        drag(window, (50, 40), (250, 140))
        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier
        ))
        assert not screen.is_open
        wait_for(lambda: copying._worker is None)

        assert not clipboard

    def test_a_right_click_leaves(self, screen, notices):
        start(TextCopy(screen, notices))

        mouse(screen.desk.windows[0], "press", (5, 5), Qt.MouseButton.RightButton)

        assert not screen.is_open

    def test_a_long_text_is_not_all_said(self, screen, notices, clipboard, words, monkeypatch):
        monkeypatch.setattr(
            platform.current, "recognize_text",
            lambda _image: [[RecognizedWord("word" * 50, QRectF())]],
        )
        start(TextCopy(screen, notices))
        drag(screen.desk.windows[0], (50, 40), (250, 140))
        wait_for(lambda: clipboard)

        assert len(clipboard[0]) == 200
        assert len(notices.confirm.call_args.args[0]) < 80

    def test_the_box_is_lit_and_the_rest_is_not(self, screen, notices):
        start(TextCopy(screen, notices))
        window = screen.desk.windows[0]
        mouse(window, "press", (100, 100))
        mouse(window, "move", (300, 200))

        shown = window.grab().toImage()
        ratio = shown.devicePixelRatio()
        at = lambda x, y: shown.pixelColor(int(x * ratio), int(y * ratio)).lightness()
        assert at(200, 150) == 255
        assert at(20, 280) < 180


class TestTheScreen:
    def test_one_that_cannot_be_read_is_said(self, notices):
        from snipux.capture import CaptureError

        screen = ToolScreen(
            Mock(capture=Mock(side_effect=CaptureError([("portal", OSError("no portal"))]))), Screens(), notices
        )

        assert screen.open(MeasureWindow) is None
        assert notices.notify.call_args.args[0].endswith("no portal")

    def test_a_window_to_a_screen_where_one_cannot_span_them(self):
        screens = [QRectF(0, 0, 200, 300), QRectF(200, 0, 200, 300)]
        desk = FrozenDesk(frame_of(page()), screens, wayland=True, build=MeasureWindow)

        assert [window.desk.span for window in desk.windows] == screens

        done = []
        desk.closed.connect(lambda: done.append(True))
        desk.windows[1].finished.emit()
        assert done == [True]

    def test_one_window_where_one_can(self):
        screens = [QRectF(0, 0, 200, 300), QRectF(200, 0, 200, 300)]
        desk = FrozenDesk(frame_of(page()), screens, wayland=False, build=MeasureWindow)

        assert len(desk.windows) == 1
        desk.close()

    def test_a_second_tool_takes_the_place_of_the_first(self, notices):
        screen = screen_of(page(), notices)
        start(Measuring(screen))
        first = screen.desk
        start(TextCopy(screen, notices))

        assert screen.desk is not first
        screen.close()
        assert screen.desk is None


class TestExtent:
    @pytest.fixture
    def image(self):
        image = page()
        painter = QPainter(image)
        painter.fillRect(100, 50, 60, 30, QColor("#336699"))
        painter.fillRect(200, 0, 10, 300, QColor("#fafafa"))
        painter.end()
        return image

    def test_a_thing(self, image):
        box = extent(image, QPoint(120, 60), 0)

        assert (box.x(), box.y(), box.width(), box.height()) == (100, 50, 60, 30)

    def test_a_gap(self, image):
        assert extent(image, QPoint(180, 60), 0).width() == 40

    def test_a_colour_near_enough(self, image):
        assert extent(image, QPoint(180, 60), 12).width() == 240

    @pytest.mark.parametrize("at", [QPoint(0, 0), QPoint(399, 299)])
    def test_a_corner(self, image, at):
        assert extent(image, at, 0).contains(at)

    def test_off_it(self, image):
        assert extent(image, QPoint(400, 10), 0).isEmpty()


class TestMeasuring:
    @pytest.fixture
    def window(self, notices, clipboard):
        image = page(size=(800, 600))
        painter = QPainter(image)
        painter.fillRect(200, 100, 120, 60, QColor("#336699"))
        painter.end()
        screen = screen_of(image, notices)
        start(Measuring(screen))
        window = screen.desk.windows[0]
        window.resize(400, 300)
        yield window
        screen.close()

    def test_what_is_hovered_over(self, window):
        mouse(window, "move", (120, 60), Qt.MouseButton.NoButton)

        box = window.measured()
        assert (box.x(), box.y(), box.width(), box.height()) == (200, 100, 120, 60)
        assert window.said(box) == "120 × 60  (60 × 30 scaled)"
        assert window.to_window(box) == QRectF(100, 50, 60, 30)

    def test_a_click_copies_it(self, window, clipboard):
        mouse(window, "press", (120, 60))
        mouse(window, "release", (120, 60))

        assert clipboard == ["120 × 60  (60 × 30 scaled)"]
        assert "Copied" in window._said

    def test_a_drag_measures_a_box(self, window, clipboard):
        drag(window, (10, 10), (60, 40))

        assert clipboard == ["100 × 60  (50 × 30 scaled)"]
        assert not window.measured().isEmpty()

    def test_the_next_press_measures_again(self, window):
        drag(window, (10, 10), (60, 40))
        mouse(window, "press", (120, 60))
        mouse(window, "release", (120, 60))

        assert window.measured().width() == 120

    def test_the_wheel_says_how_exact_to_be(self, window):
        window.wheelEvent(QWheelEvent(
            QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase, False,
        ))
        assert window._said == "Lets colours differ by 4"

    @pytest.mark.parametrize("at", [(120, 60), (398, 298), (1, 1)])
    def test_it_can_be_painted(self, window, at):
        before = window.grab().toImage()
        mouse(window, "move", at, Qt.MouseButton.NoButton)

        assert window.grab().toImage() != before

    def test_nothing_while_the_pointer_is_elsewhere(self, window):
        mouse(window, "move", (120, 60), Qt.MouseButton.NoButton)
        window.leaveEvent(QEvent(QEvent.Type.Leave))

        assert window.measured().isEmpty()


class TestAskingForOne:
    @pytest.mark.parametrize("flag, tool", [
        ("--copy-text", "text"), ("--measure", "measure"), ("--steps", "steps"),
        ("--draw", "draw"),
    ])
    def test_a_later_launch_passes_it_on(self, flag, tool):
        state = make_transport_state()
        state["claimed"] = True

        assert commands.main([flag], BackendRegistry(), FakeTransport(state)) == 0
        assert state["forwarded_tools"] == [tool]

    def test_an_older_snipux_is_said_to_be_one(self, capsys):
        state = make_transport_state()
        state["claimed"] = True
        state["acknowledges"] = Delivery.IGNORED

        assert commands.main(["--measure"], BackendRegistry(), FakeTransport(state)) == 1
        assert "older version" in capsys.readouterr().err

    def test_the_first_launch_does_it_itself(self, monkeypatch):
        asked = {}
        monkeypatch.setattr(
            commands, "become_resident", lambda *_args, **opening: asked.update(opening) or 0
        )
        commands.main(["--copy-text"], BackendRegistry(), FakeTransport(make_transport_state()))

        assert asked == {"use_tool_immediately": "text"}

    def test_every_tool_has_a_shortcut_and_a_request(self):
        assert {tool.name for tool in setup_desktop.TOOLS} == set(handoff.TOOL_REQUESTS)
        requests = [action.request for action in setup_desktop.ACTIONS]
        assert len(set(requests)) == len(requests)
        markers = [f"{action.hypr_marker} begin" for action in setup_desktop.ACTIONS]
        assert not any(
            one != other and one.startswith(other) for one in markers for other in markers
        )


class TestInTheApp:
    @pytest.fixture
    def controller(self, make_controller):
        registry = BackendRegistry()
        registry.add(FakeBackend("fake", True, capture_result=frame_of(page())))
        controller = make_controller(
            registry, FakeTransport(make_transport_state()), monitor_geometries=[DESK]
        )
        yield controller
        controller.tool_screen.close()

    @pytest.mark.parametrize("action", ["text_action", "measure_action"])
    def test_from_the_tray(self, controller, action):
        getattr(controller.menu, action).trigger()

        assert controller.tool_screen.is_open

    def test_not_over_a_snip(self, controller):
        controller.start_capture()
        controller.use_tool("measure")

        assert not controller.tool_screen.is_open
        controller.overlay.window.close()

    def test_a_snip_is_not_of_it(self, controller):
        controller.use_tool("measure")
        controller.start_capture()

        assert not controller.tool_screen.is_open
        wait_for(lambda: controller.overlay.window is not None)
        controller.overlay.window.close()
