"""The clothesline under a wheel or touchpad: following it as it turns, and
settling on a card once it stops."""

from __future__ import annotations

import datetime

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt, QVariantAnimation
from PySide6.QtGui import QImage, QWheelEvent
from PySide6.QtWidgets import QApplication

from snipux import output
from snipux.history import RecentsOverlay
from snipux.history.linemetrics import metrics_for
from snipux.history.wheeling import settled_card


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def pictures(count: int) -> list[output.CopiedItem]:
    image = QImage(400, 300, QImage.Format.Format_RGB32)
    image.fill(0xFF3366CC)
    noon = datetime.datetime(2026, 1, 2, 12, 0)
    return [
        output.CopiedItem("image", image, noon - datetime.timedelta(minutes=n))
        for n in range(count)
    ]


@pytest.fixture
def line():
    overlay = RecentsOverlay(pictures(10), [])
    overlay.resize(1280, 800)
    overlay.show()
    yield overlay.rail
    if not overlay.is_gone():
        overlay.close()


def step(line) -> int:
    return metrics_for(line.size()).step


def wheel(line, *, angle=(0, 0), pixels=(0, 0)) -> None:
    line.wheelEvent(QWheelEvent(
        QPointF(10, 10), QPointF(10, 10), QPoint(*pixels), QPoint(*angle),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase, False,
    ))


def caught_up(line) -> float:
    """Where the line is once it has finished moving."""
    animation = line._glide._animation
    if animation.state() == QVariantAnimation.State.Running:
        animation.setCurrentTime(animation.duration())
    return line._glide.at


def stop_turning(line) -> float:
    """As if a moment has gone by with nothing turned."""
    line._wheeling._idle.stop()
    line._wheeling._on_idle()
    return caught_up(line)


class TestFollowing:
    def test_one_click_of_a_wheel_moves_it_part_of_a_card(self, line):
        wheel(line, angle=(0, -120))

        assert caught_up(line) == pytest.approx(step(line) / 2)

    def test_a_touchpad_moves_it_by_the_pixel(self, line):
        for _ in range(3):
            wheel(line, pixels=(0, -30), angle=(0, -90))

        assert caught_up(line) == pytest.approx(90)

    def test_it_moves_on_from_where_it_was_headed_not_where_it_is(self, line):
        wheel(line, pixels=(0, -40))
        wheel(line, pixels=(0, -40))

        assert line._glide._animation.endValue() == pytest.approx(80)

    def test_across_moves_it_as_up_and_down_does(self, line):
        wheel(line, pixels=(-50, 3))

        assert caught_up(line) == pytest.approx(50)

    def test_up_goes_back(self, line):
        line.scroll_to(3, glide=False)
        wheel(line, pixels=(0, 60))

        assert caught_up(line) == pytest.approx(3 * step(line) - 60)

    def test_the_count_changes_as_it_passes_a_card(self, line):
        changed = []
        line.scrolled.connect(lambda: changed.append(line.first))

        wheel(line, pixels=(0, -step(line) // 3))
        assert changed == [] and line.first == 0
        wheel(line, pixels=(0, -step(line) // 3))

        assert changed == [1]
        assert line.count_text().startswith("2")

    def test_the_line_sways_the_way_it_is_pulled(self, line):
        line._sway.stop()
        wheel(line, pixels=(0, -step(line)))

        assert line._sway._animation.state() == QVariantAnimation.State.Running
        assert line._sway._degrees < 0


class TestSettling:
    def test_a_card_comes_to_rest_at_the_left(self, line):
        wheel(line, pixels=(0, -round(step(line) * 1.1)))

        assert stop_turning(line) == step(line)
        assert line.first == 1

    def test_one_click_of_a_wheel_is_enough_to_go_on_a_card(self, line):
        wheel(line, angle=(0, -120))

        assert stop_turning(line) == step(line)
        assert line.first == 1

    def test_a_nudge_falls_back(self, line):
        wheel(line, pixels=(0, -20))

        assert stop_turning(line) == 0
        assert line.first == 0

    def test_it_leans_the_way_it_was_going(self):
        assert settled_card(130, 100, 1) == 2
        assert settled_card(170, 100, -1) == 1
        assert settled_card(140, 100, 0) == 1

    def test_a_key_or_an_arrow_takes_over(self, line):
        wheel(line, pixels=(0, -50))
        line.scroll_to(4)

        assert not line._wheeling._idle.isActive()
        assert caught_up(line) == 4 * step(line)


class TestEnds:
    def test_it_gives_a_little_before_the_first_and_comes_back(self, line):
        for _ in range(5):
            wheel(line, pixels=(0, 200))

        assert -step(line) / 4 < caught_up(line) < 0
        assert stop_turning(line) == 0
        assert line.first == 0

    def test_it_stops_at_the_last_card(self, line):
        for _ in range(40):
            wheel(line, angle=(0, -120))
        end = line._last_first() * step(line)

        assert end < caught_up(line) < end + step(line) / 4
        assert stop_turning(line) == end
        assert line.first == line._last_first()
        assert not line.right_arrow.isVisible()
