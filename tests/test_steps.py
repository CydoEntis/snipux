"""Recording steps, and the guide they make."""

from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPoint, QPointF, QRectF, QSizeF
from PySide6.QtGui import QColor, QCursor, QImage, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from snipux import output, platform
from snipux.app.steps import flow as flow_module
from snipux.app.steps.clicks import ClickWatch
from snipux.app.steps.flow import StepsFlow
from snipux.capture import BackendRegistry, CaptureError, Frame
from snipux.guide import Guide, GuideWindow, document
from snipux.guide.spot import mark_spot
from snipux.guide.steps import make_step
from snipux.platform.base.inputwatch import Button, Clicked, InputWatch, Pressed

SCREENS = [QRectF(0, 0, 400, 300), QRectF(400, 0, 400, 300)]


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def plain(colour="#ffffff", width=800, height=300) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    return image


def wait_for(condition) -> None:
    until = time.monotonic() + 5
    while not condition() and time.monotonic() < until:
        QTest.qWait(5)
    assert condition()


class Watch(InputWatch):
    def __init__(self):
        self.next, self.closed = [], False

    def poll(self):
        told, self.next = self.next, []
        return told

    def close(self):
        self.closed = True


@pytest.fixture
def watch(monkeypatch):
    watch = Watch()
    monkeypatch.setattr(platform.current, "watch_input", lambda: watch)
    monkeypatch.setattr(platform.current, "exclude_from_capture", lambda _bar: True)
    return watch


@pytest.fixture
def by_hand(monkeypatch):
    monkeypatch.setattr(platform.current, "watch_input", lambda: None)
    monkeypatch.setattr(platform.current, "input_watch_unavailable_reason", lambda: "No clicks here")
    monkeypatch.setattr(platform.current, "exclude_from_capture", lambda _bar: False)
    monkeypatch.setattr(flow_module, "_BAR_GONE_MS", 0)


@pytest.fixture
def flow(monkeypatch):
    backend = Mock(
        capture=lambda: Frame(
            image=plain(width=1600, height=600), logical_origin=QPointF(0, 0),
            logical_size=QSizeF(800, 300),
        ),
        is_available=lambda: True, is_unnoticed=lambda: True,
    )
    screens = Mock(geometries=lambda: SCREENS)
    flow = StepsFlow(BackendRegistry([backend]), screens, Mock())
    yield flow
    flow.discard()
    for window in list(flow.windows):
        window._is_saved = True
        window.close()


def click(flow, watch, at=(500, 100)) -> None:
    flow._clicks.clicked.emit(QPoint(*at))


class TestTakingThem:
    def test_each_click_is_one_of_the_screen_it_was_on(self, flow, watch):
        flow.start_or_take()
        click(flow, watch)
        click(flow, watch, (10, 10))
        flow.finish()
        wait_for(lambda: flow.windows)

        steps = flow.windows[0].guide.steps
        assert [(step.size.width(), step.size.height()) for step in steps] == [(800, 600)] * 2
        # (500, 100) is 100 in on the second screen, at two pixels to one.
        near = steps[0].picture.pixelColor(200, 200)
        assert near != QColor("white")
        assert steps[0].picture.pixelColor(700, 500) == QColor("white")
        assert not flow.is_running and watch.closed

    def test_the_bar_counts_and_undoes(self, flow, watch):
        flow.start_or_take()
        click(flow, watch)
        click(flow, watch)
        assert flow.bar._message.text() == "2 steps"

        flow.bar.undoClicked.emit()
        assert flow.bar._message.text() == "1 step"
        flow.bar.grab()

        flow.finish()
        wait_for(lambda: flow.windows)
        assert len(flow.windows[0].guide.steps) == 1

    def test_its_shortcut_again_takes_one_at_the_pointer(self, flow, watch):
        flow.start_or_take()
        flow.start_or_take()

        assert flow._taker.count == 1

    def test_discard_opens_nothing(self, flow, watch):
        flow.start_or_take()
        click(flow, watch)
        flow.bar.discardClicked.emit()
        QTest.qWait(30)

        assert not flow.windows and not flow.is_running

    def test_none_taken_is_said(self, flow, watch):
        flow.start_or_take()
        flow.finish()

        flow._notices.say.assert_called_with("No steps were taken.")

    def test_a_screen_that_cannot_be_grabbed_is_said(self, flow, watch, monkeypatch):
        flow.start_or_take()
        monkeypatch.setattr(flow._taker, "_grab", Mock(side_effect=CaptureError([])))
        click(flow, watch)

        assert flow._notices.warn.called and flow._taker.count == 0

    def test_enough_is_enough(self, flow, watch, monkeypatch):
        monkeypatch.setattr("snipux.guide.steps.MOST_STEPS", 2)
        flow.start_or_take()
        click(flow, watch)
        click(flow, watch)

        wait_for(lambda: flow.windows)
        assert not flow.is_running

    def test_quitting_opens_it_at_once(self, flow, watch):
        flow.start_or_take()
        click(flow, watch)
        flow.open_before_quitting()

        assert len(flow.windows[0].guide.steps) == 1


class TestWithNoClicksToSee:
    def test_why_is_said_and_they_are_taken_by_hand(self, flow, by_hand):
        flow.start_or_take()
        assert "No clicks here" in flow._notices.say.call_args.args[0]

        flow.bar.takeClicked.emit()
        assert not flow.bar.isVisible()
        wait_for(lambda: flow._taker.count == 1)
        assert flow.bar.isVisible()

        flow.start_or_take()
        wait_for(lambda: flow._taker.count == 2)

    def test_one_that_ends_meanwhile(self, flow, by_hand):
        flow.start_or_take()
        flow.bar.takeClicked.emit()
        flow.discard()
        QTest.qWait(30)

        assert not flow.is_running


class TestSeeingClicks:
    @pytest.fixture
    def seen(self, watch, monkeypatch):
        clicks = ClickWatch()
        seen = []
        clicks.clicked.connect(seen.append)
        clicks.start()
        clicks._input._timer.stop()
        monkeypatch.setattr(QCursor, "pos", staticmethod(lambda: QPoint(*self.at)))
        monkeypatch.setattr(QApplication, "topLevelAt", staticmethod(lambda _at: None))
        self.at = (50, 60)
        yield clicks, seen
        clicks.stop()

    def test_where_it_was(self, seen, watch):
        clicks, told = seen
        watch.next = [Clicked(Button.LEFT)]
        clicks._input._poll()
        watch.next = [Pressed("Ctrl+S")]
        clicks._input._poll()

        assert told == [QPoint(50, 60)]

    def test_a_double_click_is_one(self, seen, watch):
        clicks, told = seen
        for _ in range(2):
            watch.next = [Clicked(Button.LEFT)]
            clicks._input._poll()
        self.at = (150, 60)
        watch.next = [Clicked(Button.LEFT)]
        clicks._input._poll()

        assert told == [QPoint(50, 60), QPoint(150, 60)]

    def test_not_on_anything_of_snipuxs(self, seen, watch, monkeypatch):
        clicks, told = seen
        monkeypatch.setattr(QApplication, "topLevelAt", staticmethod(lambda _at: object()))
        watch.next = [Clicked(Button.LEFT)]
        clicks._input._poll()

        assert told == []


def guide_of(count=2) -> Guide:
    return Guide("Set <it> up", [
        make_step(plain(width=300, height=200), QPointF(50, 50), f"Do {n} & more")
        for n in range(1, count + 1)
    ])


class TestTheSpot:
    @pytest.mark.parametrize("size", [(60, 40), (5000, 3000)])
    def test_it_is_seen_and_the_rest_is_left(self, size):
        marked = mark_spot(plain(width=size[0], height=size[1]), QPointF(10, 10))

        assert marked.pixelColor(10, 10) != QColor("white")
        assert marked.pixelColor(size[0] - 1, size[1] - 1) == QColor("white")


class TestWritingItOut:
    def test_a_page_has_all_of_it_and_nothing_of_anyone_elses(self, tmp_path):
        path = tmp_path / "guide.html"
        document.write(guide_of(), path)
        page = path.read_text(encoding="utf-8")

        assert "Set &lt;it&gt; up" in page and "Do 2 &amp; more" in page
        assert page.count("data:image/png;base64,") == 2
        assert "http" not in page

    def test_a_pdf(self, tmp_path):
        path = tmp_path / "guide.pdf"
        document.write(guide_of(5), path)

        assert path.read_bytes().startswith(b"%PDF") and path.stat().st_size > 2000

    def test_a_picture(self, tmp_path):
        path = tmp_path / "guide.png"
        document.write(guide_of(), path)
        picture = QImage(str(path))

        assert picture.height() > 2 * 200
        assert document.as_picture(guide_of(4)).height() > picture.height()

    def test_one_too_tall_to_paint_is_smaller(self, monkeypatch):
        monkeypatch.setattr(document, "_TALLEST", 200)

        assert document.as_picture(guide_of()).height() <= 200

    @pytest.mark.parametrize("name", ["gone/guide.html", "gone/guide.pdf", "gone/guide.png"])
    def test_one_that_cannot_be_written_says_so(self, tmp_path, name):
        with pytest.raises(OSError):
            document.write(guide_of(1), tmp_path / name)

    def test_what_it_is_called(self):
        assert document.named(Path("a/b")) == Path("a/b.html")
        assert document.named(Path("a/b.PDF")) == Path("a/b.PDF")
        assert document.named(Path("a/v1.2")) == Path("a/v1.2.html")


class TestItsWindow:
    @pytest.fixture
    def window(self, tmp_path):
        window = GuideWindow(guide_of(3), tmp_path)
        window.show()
        yield window
        window._is_saved = True
        window.close()

    def test_words_are_written_on_it(self, window):
        window.rows[0].field.setText("")
        QTest.keyClicks(window.rows[0].field, "Open the menu")
        QTest.keyClicks(window.title_field, "!")

        assert window.guide.steps[0].words == "Open the menu"
        assert window.guide.title == "Set <it> up!"
        window.grab()

    def test_steps_move_and_go(self, window):
        one, two, three = window.guide.steps
        window.rows[0].down_button.click()
        assert window.guide.steps == [two, one, three]
        window.rows[2].remove_button.click()
        assert window.guide.steps == [two, one]
        assert not window.rows[0].up_button.isEnabled()
        assert not window.rows[1].down_button.isEnabled()

    def test_it_is_saved_under_its_title(self, window, monkeypatch, tmp_path):
        asked, told = [], []
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName",
            lambda _parent, _title, start, _filters: asked.append(start) or (start, ""),
        )
        window.saved.connect(told.append)
        window.save_button.click()

        assert asked == [str(tmp_path / "Set it up.html")]
        assert told == [tmp_path / "Set it up.html"] and told[0].exists()

    def test_copying_it(self, window):
        pictures = []
        window.copied.connect(pictures.append)
        window.copy_button.click()

        assert pictures[0].height() > 600

    @pytest.mark.parametrize("answer, closes", [
        (QMessageBox.StandardButton.Cancel, False), (QMessageBox.StandardButton.Discard, True),
    ])
    def test_closing_one_that_is_not_saved_asks(self, window, monkeypatch, answer, closes):
        monkeypatch.setattr(QMessageBox, "question", lambda *_args: answer)
        window.close()

        assert window.isVisible() is not closes

    def test_a_save_that_fails_keeps_it_open(self, window, monkeypatch, tmp_path):
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName",
            lambda *_args: (str(tmp_path / "no" / "guide.html"), ""),
        )
        monkeypatch.setattr(QMessageBox, "question", lambda *_a: QMessageBox.StandardButton.Save)
        warned = []
        monkeypatch.setattr(QMessageBox, "warning", lambda *args: warned.append(args))
        window.close()

        assert warned and window.isVisible()
