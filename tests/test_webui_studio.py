"""The helper that draws the bars: when it runs, what is seen until it does,
and what is left when it goes."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QObject, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPaintEvent
from PySide6.QtWidgets import QApplication, QWidget

from review_support import qapp  # noqa: F401
from snipux.flowbars import RecordingBar
from snipux.webui import remembered
from snipux.webui.painted import Painted
from snipux.webui.studio import mouse, studio, wire


class FakeHelper(QObject):
    ready = Signal()
    asked = Signal(str, str, str)
    drawn = Signal(int, QImage)
    cursor_changed = Signal(int)
    died = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.told = []
        self.stopped = False

    def say(self, message):
        self.told.append(message)

    def stop(self):
        self.stopped = True


@pytest.fixture
def the_studio(qapp, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(studio, "HelperProcess", FakeHelper)
    monkeypatch.setattr(studio.Studio, "is_hopeless", False)
    monkeypatch.setattr(remembered, "folder", lambda: tmp_path / "bar-pictures")
    made = studio.Studio()
    monkeypatch.setattr(studio, "_studio", made)
    return made


@pytest.fixture
def bar(the_studio):
    bar = RecordingBar()
    bar.set_live("0:12")
    bar.painted = Painted(bar, looks_the_same=True)
    yield bar
    bar.close()


def _put_up(bar, the_studio) -> FakeHelper:
    """On show for long enough that its helper is started."""
    bar.show()
    the_studio._starting.timeout.emit()
    return the_studio._helper


def _picture_of(bar, colour="red") -> QImage:
    picture = QImage(bar.size(), QImage.Format.Format_ARGB32_Premultiplied)
    picture.fill(QColor(colour))
    return picture


def _press(bar, control) -> None:
    at = QPointF(control.mapTo(bar, control.rect().center()))
    left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    for kind, held in (
        (QEvent.Type.MouseButtonPress, left), (QEvent.Type.MouseButtonRelease, none),
    ):
        QApplication.sendEvent(bar.painted, QMouseEvent(
            kind, at, bar.mapToGlobal(at), left, held, Qt.KeyboardModifier.NoModifier))


class TestWhenItRuns:
    def test_nothing_is_started_before_a_bar_is_wanted(self, bar, the_studio):
        assert the_studio._helper is None

    def test_a_bar_put_up_starts_it_but_not_in_its_way(self, bar, the_studio):
        bar.show()

        assert the_studio._helper is None
        assert the_studio._starting.isActive()
        assert _put_up(bar, the_studio) is not None

    def test_it_is_let_go_once_nothing_was_on_show_for_a_while(self, bar, the_studio):
        helper = _put_up(bar, the_studio)
        helper.ready.emit()
        bar.hide()

        the_studio._idle.timeout.emit()

        assert helper.stopped and not the_studio.begun

    def test_it_stays_while_a_bar_is_up(self, bar, the_studio):
        helper = _put_up(bar, the_studio)

        the_studio._idle.timeout.emit()

        assert not helper.stopped

    def test_the_next_bar_starts_another(self, bar, the_studio):
        first = _put_up(bar, the_studio)
        bar.hide()
        the_studio.rest()

        assert _put_up(bar, the_studio) not in (None, first)


class TestWhenItDies:
    def test_the_bars_on_show_look_as_qt_has_them(self, bar, the_studio):
        _put_up(bar, the_studio).ready.emit()

        the_studio._helper.died.emit()

        assert not bar.painted.is_on_show()

    def test_one_that_never_starts_is_not_tried_for_ever(self, the_studio, monkeypatch):
        monkeypatch.undo()
        monkeypatch.setattr(studio, "HelperProcess", FakeHelper)
        made = studio.Studio()
        monkeypatch.setattr(
            studio.Studio, "is_hopeless", property(lambda self: self._failures >= 2))
        for _again in range(2):
            made.wake()
            made._starting.timeout.emit()
            made._helper.died.emit()

        made.wake()

        assert made._helper is None and not made._starting.isActive()


class TestBeforeItIsThere:
    def test_the_bar_is_shown_as_it_was_last_time(self, bar, the_studio):
        node = bar.painted.mirror.describe()
        remembered.keep(remembered.name_of(bar.painted, node), _picture_of(bar))

        bar.show()
        the_studio.refresh()

        assert bar.painted._picture is not None
        assert not bar.painted.is_live

    def test_a_press_works_all_the_same(self, bar, the_studio):
        paused = []
        bar.pauseClicked.connect(lambda: paused.append(True))
        bar.show()

        _press(bar, bar.pause_button)

        assert paused == [True]

    def test_the_mouse_is_the_page_s_once_it_drew_the_bar(self, bar, the_studio):
        paused = []
        bar.pauseClicked.connect(lambda: paused.append(True))
        helper = _put_up(bar, the_studio)
        helper.ready.emit()
        helper.drawn.emit(bar.painted.name, _picture_of(bar))

        _press(bar, bar.pause_button)

        assert paused == []
        assert [each["do"] for each in helper.told][-2:] == ["mouse", "mouse"]

    def test_with_nothing_remembered_qt_s_look_is_not_seen_first(self, bar, the_studio):
        bar.show()

        assert bar.painted._masked
        assert bar.painted._picture is None


    def test_a_bar_that_goes_takes_the_mouse_with_it(self, bar, the_studio):
        helper = _put_up(bar, the_studio)
        helper.ready.emit()
        helper.drawn.emit(bar.painted.name, _picture_of(bar))
        _press(bar, bar.pause_button)

        bar.hide()

        assert helper.told[-1] == {"do": "leave"}


class TestTheFrozenScreenGoesFirst:
    @pytest.fixture
    def overlay(self, the_studio):
        """A window with a bar in it, as the capture overlay is."""
        overlay = QWidget()
        overlay.resize(600, 300)
        overlay.bar = RecordingBar(overlay)
        overlay.bar.setWindowFlags(Qt.WindowType.Widget)
        overlay.bar.painted = Painted(overlay.bar, looks_the_same=True)
        yield overlay
        overlay.close()

    def test_a_bar_asks_for_its_picture_once_that_was_painted(self, overlay, the_studio):
        overlay.show()
        overlay.bar.painted._waits = True
        the_studio._soon.stop()
        the_studio.soon(60)

        QApplication.sendEvent(overlay, QPaintEvent(overlay.rect()))

        assert the_studio._soon.interval() == 0
        assert not overlay.bar.painted._waits

    def test_a_bar_put_up_on_one_that_is_there_does_not_wait(self, overlay, the_studio):
        overlay.bar.hide()
        overlay.show()
        QApplication.processEvents()

        overlay.bar.show()

        assert not overlay.bar.painted._waits

    def test_the_bar_is_not_seen_in_qt_s_look_meanwhile(self, bar, the_studio):
        bar.show()

        assert bar.painted.eventFilter(bar, QEvent(QEvent.Type.Paint))


class TestWhatIsRemembered:
    def test_a_widget_made_again_is_known_by_its_look(self, bar, the_studio):
        again = RecordingBar()
        again.set_live("0:12")
        again.painted = Painted(again)
        names = {
            remembered.name_of(each.painted, each.painted.mirror.describe())
            for each in (bar, again)
        }

        assert len(names) == 1

    def test_the_newest_like_it_does_for_another_state(self, bar, the_studio):
        remembered.keep("Bar-10x10-look-one.png", _picture_of(bar))

        assert remembered.recall("Bar-10x10-look-two.png") is not None
        assert remembered.recall("Bar-10x10-look-two.png", like_it=False) is None
        assert remembered.recall("Bar-10x10-other-two.png") is None

    def test_the_oldest_are_thrown_away(self, bar, the_studio, monkeypatch):
        monkeypatch.setattr(remembered, "_MOST", 2)
        for name in "abc":
            remembered.keep(f"Bar-10x10-look-{name}.png", _picture_of(bar))

        assert len(list(remembered.folder().iterdir())) == 2


class TestTheWire:
    def test_a_picture_arrives_in_pieces(self, qapp):  # noqa: F811
        picture = QImage(7, 5, QImage.Format.Format_ARGB32_Premultiplied)
        picture.fill(QColor("teal"))
        about, drawn = wire.picture_sent(picture)
        sent = wire.framed({"said": "drawn", **about}, drawn) + wire.framed({"said": "é"})
        reader, heard = wire.Reader(), []
        for start in range(0, len(sent), 11):
            heard += reader.feed(sent[start:start + 11])

        assert [message["said"] for message, _drawn in heard] == ["drawn", "é"]
        assert wire.picture_read(*heard[0]) == picture

    def test_a_press_is_the_same_on_the_other_side(self, qapp):  # noqa: F811
        event = QMouseEvent(
            QEvent.Type.MouseButtonPress, QPointF(1, 2), QPointF(1, 2),
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.ShiftModifier,
        )

        heard = mouse.heard(mouse.said(event, QPointF(30, 40)))

        assert (heard.type(), heard.position()) == (event.type(), QPointF(30, 40))
        assert (heard.button(), heard.modifiers()) == (event.button(), event.modifiers())
