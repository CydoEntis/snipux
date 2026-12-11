"""Drawing on the live screen: the marks, their fading, the bar and the windows."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux import platform, shapes
from snipux.design import tokens
from snipux.livedraw import LiveDrawing
from snipux.livedraw.ink import FADE_S, HOLD_S

# Two monitors side by side, in virtual-desktop logical pixels.
LEFT_MONITOR = QRectF(0, 0, 800, 600)
RIGHT_MONITOR = QRectF(800, 0, 800, 600)
RED = QColor(dict(tokens.INK_SWATCHES)["Red"])
SKY = dict(tokens.INK_SWATCHES)["Sky"]
LEFT = Qt.MouseButton.LeftButton


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def drawing(qapp, clock):
    session = LiveDrawing([LEFT_MONITOR, RIGHT_MONITOR], RIGHT_MONITOR, clock)
    session.show(lambda monitor: None)
    yield session
    session.close()


def left_of(drawing):
    return drawing.canvases[0]


def right_of(drawing):
    return drawing.canvases[1]


def stroke(canvas, *points) -> None:
    """Pressed at the first point, through the rest, in the canvas's own
    logical pixels."""
    first, *rest = (QPoint(*point) for point in points)
    QTest.mousePress(canvas, LEFT, Qt.KeyboardModifier.NoModifier, first)
    for point in rest:
        QTest.mouseMove(canvas, point)
    QTest.mouseRelease(canvas, LEFT, Qt.KeyboardModifier.NoModifier, rest[-1])


def painted(canvas, x: float, y: float) -> QColor:
    """The colour at logical (x, y) of the canvas, at whatever scale it is
    drawn: the suite also runs at QT_SCALE_FACTOR=1.5."""
    image = canvas.grab().toImage()
    ratio = image.devicePixelRatio()
    return image.pixelColor(round(x * ratio), round(y * ratio))


def is_inked(colour: QColor) -> bool:
    return colour.alpha() > 200 and colour.red() > 180 and colour.green() < 120


class TestTheWindows:
    def test_one_lies_over_each_monitor(self, drawing):
        assert [canvas.monitor for canvas in drawing.canvases] == [LEFT_MONITOR, RIGHT_MONITOR]
        for canvas in drawing.canvases:
            assert canvas.isVisible()
            assert QRectF(canvas.geometry()) == canvas.monitor

    def test_the_desktop_shows_through(self, drawing):
        assert left_of(drawing).testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # Clear enough to see through, but not wholly: a wholly clear pixel
        # lets the click through to the program under it on Windows.
        assert 0 < painted(left_of(drawing), 400, 300).alpha() < 5

    def test_the_bar_and_the_keyboard_are_on_the_home_monitor(self, drawing):
        assert drawing.home is right_of(drawing)
        assert drawing.bar.parent() is right_of(drawing)
        bar = drawing.bar.geometry()
        assert QRectF(right_of(drawing).rect()).contains(QRectF(bar))
        assert bar.center().x() == pytest.approx(RIGHT_MONITOR.width() / 2, abs=1)

    def test_none_is_kept_out_of_a_recording(self, qapp, clock, monkeypatch):
        kept_out = []
        monkeypatch.setattr(platform.current, "exclude_from_capture", kept_out.append)
        session = LiveDrawing([LEFT_MONITOR, RIGHT_MONITOR], LEFT_MONITOR, clock)
        session.show(lambda monitor: None)
        stroke(session.canvases[0], (10, 10), (90, 90))

        assert kept_out == []
        session.close()


class TestDrawing:
    def test_a_stroke_is_drawn_where_the_pointer_went(self, drawing):
        stroke(left_of(drawing), (50, 50), (150, 50), (150, 150))

        (mark,) = drawing.ink.store.marks
        assert isinstance(mark, shapes.Pen)
        assert mark.points[0] == QPointF(50, 50)
        assert mark.points[-1] == QPointF(150, 150)
        assert is_inked(painted(left_of(drawing), 100, 50))
        assert not is_inked(painted(left_of(drawing), 100, 120))

    def test_a_mark_is_kept_where_it_is_on_the_desktop(self, drawing):
        stroke(right_of(drawing), (50, 50), (150, 50))

        (mark,) = drawing.ink.store.marks
        assert mark.points[0] == QPointF(850, 50)
        assert is_inked(painted(right_of(drawing), 100, 50))
        assert not is_inked(painted(left_of(drawing), 100, 50))

    def test_one_drawn_off_the_edge_carries_on_on_the_next_monitor(self, drawing):
        stroke(left_of(drawing), (750, 100), (850, 100))

        assert is_inked(painted(right_of(drawing), 20, 100))

    def test_a_click_draws_nothing(self, drawing):
        QTest.mouseClick(left_of(drawing), LEFT, Qt.KeyboardModifier.NoModifier, QPoint(60, 60))

        assert not drawing.ink.store

    def test_a_press_on_the_bar_draws_nothing(self, drawing):
        bar = drawing.bar
        between = QPoint(bar.width() - 2, bar.height() // 2)
        QTest.mousePress(bar, LEFT, Qt.KeyboardModifier.NoModifier, between)
        QTest.mouseMove(right_of(drawing), QPoint(20, 20))
        QTest.mouseRelease(right_of(drawing), LEFT, Qt.KeyboardModifier.NoModifier, QPoint(20, 20))

        assert not drawing.ink.store

    @pytest.mark.parametrize("tool, kind", [
        ("highlighter", shapes.Highlighter), ("arrow", shapes.Arrow),
        ("rect", shapes.Rectangle), ("ellipse", shapes.Ellipse),
    ])
    def test_each_tool_from_the_bar(self, drawing, tool, kind):
        drawing.bar.tool_buttons[tool].clicked.emit()
        stroke(left_of(drawing), (40, 40), (140, 120))

        assert isinstance(drawing.ink.store.marks[0], kind)
        assert [name for name, b in drawing.bar.tool_buttons.items() if b._active] == [tool]

    @pytest.mark.parametrize("key, kind", [
        (Qt.Key.Key_R, shapes.Rectangle), (Qt.Key.Key_A, shapes.Arrow),
        (Qt.Key.Key_O, shapes.Ellipse), (Qt.Key.Key_H, shapes.Highlighter),
    ])
    def test_each_tool_by_its_letter(self, drawing, key, kind):
        QTest.keyClick(left_of(drawing), key)
        stroke(left_of(drawing), (40, 40), (140, 120))

        assert isinstance(drawing.ink.store.marks[0], kind)

    def test_a_colour_from_the_bar_or_its_number(self, drawing):
        sky = next(s for s in drawing.bar.swatches if s.hex_colour == SKY)
        sky.clicked.emit()
        stroke(left_of(drawing), (40, 40), (140, 40))
        QTest.keyClick(left_of(drawing), Qt.Key.Key_2)
        stroke(left_of(drawing), (40, 80), (140, 80))

        first, second = drawing.ink.store.marks
        assert first.colour == QColor(SKY)
        assert second.colour == RED
        assert [s.hex_colour for s in drawing.bar.swatches if s._active] == [RED.name()]


class TestFading:
    def test_a_mark_holds_then_fades_then_is_gone(self, drawing, clock):
        stroke(left_of(drawing), (50, 50), (150, 50))
        (mark,) = drawing.ink.store.marks

        clock.now += HOLD_S
        assert drawing.ink.strength(mark) == 1.0
        full = painted(left_of(drawing), 100, 50).alpha()
        clock.now += FADE_S / 2
        assert drawing.ink.strength(mark) == pytest.approx(0.5)
        assert painted(left_of(drawing), 100, 50).alpha() < full * 0.7
        clock.now += FADE_S
        drawing.ink.tick()

        assert not drawing.ink.store
        assert not is_inked(painted(left_of(drawing), 100, 50))

    def test_it_is_on_to_begin_with_and_repaints_only_while_needed(self, drawing, clock):
        assert drawing.ink.fades
        assert not drawing._fade_timer.isActive()
        stroke(left_of(drawing), (50, 50), (150, 50))
        assert drawing._fade_timer.isActive()

        clock.now += HOLD_S + FADE_S + 1
        drawing.ink.tick()

        assert not drawing._fade_timer.isActive()

    def test_each_fades_from_when_it_was_drawn(self, drawing, clock):
        stroke(left_of(drawing), (50, 50), (150, 50))
        clock.now += HOLD_S
        stroke(left_of(drawing), (50, 90), (150, 90))
        clock.now += FADE_S
        drawing.ink.tick()

        older, newer = drawing.ink.store.marks
        assert [mark for mark, _strength in drawing.ink.shown()] == [newer]

    def test_off_they_stay(self, drawing, clock):
        drawing.bar.fade_button.clicked.emit()
        stroke(left_of(drawing), (50, 50), (150, 50))
        clock.now += 1000
        drawing.ink.tick()

        assert len(drawing.ink.store) == 1
        assert is_inked(painted(left_of(drawing), 100, 50))
        assert not drawing._fade_timer.isActive()

    def test_back_on_they_get_their_few_seconds_from_then(self, drawing, clock):
        drawing.bar.fade_button.clicked.emit()
        stroke(left_of(drawing), (50, 50), (150, 50))
        clock.now += 1000
        drawing.bar.fade_button.clicked.emit()

        (mark,) = drawing.ink.store.marks
        assert drawing.ink.fades
        assert drawing.ink.strength(mark) == 1.0
        clock.now += HOLD_S + FADE_S
        assert drawing.ink.strength(mark) == 0.0

    def test_the_bar_says_which(self, drawing):
        before = drawing.bar.fade_button._label
        drawing.bar.fade_button.clicked.emit()

        assert drawing.bar.fade_button._label != before


class TestTakingBack:
    def test_ctrl_z_takes_back_the_last_mark(self, drawing):
        stroke(left_of(drawing), (50, 50), (150, 50))
        stroke(right_of(drawing), (50, 90), (150, 90))
        first = drawing.ink.store.marks[0]

        QTest.keyClick(left_of(drawing), Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)

        assert drawing.ink.store.marks == (first,)
        assert not is_inked(painted(right_of(drawing), 100, 90))

    def test_clear_takes_every_mark_and_ctrl_z_brings_them_back(self, drawing, clock):
        stroke(left_of(drawing), (50, 50), (150, 50))
        stroke(right_of(drawing), (50, 90), (150, 90))
        drawing.bar.clear_button.clicked.emit()
        assert not drawing.ink.store
        assert not is_inked(painted(left_of(drawing), 100, 50))

        clock.now += HOLD_S + FADE_S
        QTest.keyClick(left_of(drawing), Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)

        # Back as though just drawn, or they would come back already faded.
        assert len(drawing.ink.shown()) == 2
        assert is_inked(painted(left_of(drawing), 100, 50))


class TestEnding:
    def test_esc(self, drawing):
        ended = []
        drawing.closed.connect(lambda: ended.append(True))
        QTest.keyClick(left_of(drawing), Qt.Key.Key_Escape)

        assert ended == [True]
        assert not any(canvas.isVisible() for canvas in drawing.canvases)

    def test_done(self, drawing):
        ended = []
        drawing.closed.connect(lambda: ended.append(True))
        drawing.bar.done_button.clicked.emit()

        assert ended == [True]
        assert not any(canvas.isVisible() for canvas in drawing.canvases)

    def test_nothing_drawn_is_written_anywhere(self, drawing, tmp_path):
        before = sorted(tmp_path.rglob("*"))
        stroke(left_of(drawing), (50, 50), (150, 50))
        drawing.close()

        assert sorted(tmp_path.rglob("*")) == before
