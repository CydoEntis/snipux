"""The tour, lessons, guide, update and Pro windows read into nodes for the
page, and its answers done to them."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF

from review_support import make_image, qapp  # noqa: F401
from snipux.app.updating import stages
from snipux.app.updating.window import UpdateWindow
from snipux.guide import Guide, GuideWindow
from snipux.guide.steps import make_step
from snipux.lessons.topics import LESSONS
from snipux.lessons.window import LessonWindow
from snipux.pro.card import LockedCard
from snipux.tour import TourWindow, tour_pages
from snipux.webui.mirror import Mirror


@pytest.fixture
def tour(qapp):  # noqa: F811
    return TourWindow(tour_pages({"snip": "Control+Alt+S"}))


@pytest.fixture
def lesson(qapp):  # noqa: F811
    return LessonWindow(LESSONS[0], LESSONS[0].steps({}))


@pytest.fixture
def guide(qapp, tmp_path):  # noqa: F811
    steps = [make_step(make_image(), QPointF(9, 9), words) for words in "abc"]
    return GuideWindow(Guide("How to", steps), tmp_path)


def _words(guide) -> str:
    return "".join(step.words for step in guide.guide.steps)


class TestTheTour:
    def test_every_page_is_told_and_the_keys_of_each(self, tour):
        node = Mirror(tour).describe()

        assert len(node["steps"]) == len(tour.pages)
        assert node["steps"][0]["keys"] == ["Ctrl", "Alt", "S"]
        assert node["oneSize"]

    def test_a_dot_goes_to_its_page_and_back(self, tour):
        mirror = Mirror(tour)
        node = mirror.describe()

        mirror.act(node["id"], "turn", 3)
        assert tour.index == 3
        mirror.act(node["id"], "turn", 1)
        assert tour.index == 1

    def test_no_page_past_the_last_closes_it(self, tour):
        tour.show()
        mirror = Mirror(tour)

        mirror.act(mirror.describe()["id"], "turn", 99)

        assert tour.is_last and tour.isVisible()
        tour.close()


class TestALesson:
    def test_its_picture_shows_through_where_it_is(self, lesson):
        lesson.show()
        mirror = Mirror(lesson)
        node = mirror.describe()

        assert mirror.holes[0].size() == lesson.stage.size()
        assert node["stage"][2:] == [lesson.stage.width(), lesson.stage.height()]
        lesson.close()

    def test_trying_a_step_is_asked_of_the_window(self, lesson):
        tried = []
        lesson.tried.connect(tried.append)
        mirror = Mirror(lesson)

        mirror.act(mirror.describe()["aside"]["id"], "press", None)

        assert tried == [LESSONS[0].steps({})[0].action]


class TestAGuide:
    def test_words_are_written_and_a_step_removed(self, guide):
        mirror = Mirror(guide)
        steps = mirror.describe()["steps"]

        mirror.act(steps[0]["field"], "type", "x")
        mirror.act(steps[1]["remove"], "press", None)

        assert _words(guide) == "xc"

    @pytest.mark.parametrize("order", ["bca", "cab", "cba", "abc"])
    def test_steps_go_where_they_were_dragged(self, guide, order):
        mirror = Mirror(guide)
        node = mirror.describe()
        keys = {step["words"]: step["key"] for step in node["steps"]}

        mirror.act(node["id"], "order", [keys[words] for words in order])

        assert _words(guide) == order

    def test_a_picture_is_not_sent_again_when_its_step_moved(self, guide):
        mirror = Mirror(guide)
        node = mirror.describe()
        mirror.pictures.take_fresh()

        mirror.act(node["id"], "order", [step["key"] for step in reversed(node["steps"])])
        mirror.describe()

        assert mirror.pictures.take_fresh() == {}


class TestAnUpdate:
    def test_how_far_it_is_and_what_can_be_done(self, qapp):  # noqa: F811
        window = UpdateWindow()
        taken = []
        window.accepted.connect(taken.append)
        window.show_stage(stages.downloading("9.9"))
        window.show_progress(50, 200)
        mirror = Mirror(window)
        node = mirror.describe()

        assert node["working"] and node["percent"] == 25
        mirror.act(node["buttons"][-1]["id"], "press", None)
        assert taken == [stages.Offer.CANCEL]

    def test_there_is_no_telling_before_it_starts(self, qapp):  # noqa: F811
        window = UpdateWindow()
        window.show_stage(stages.checking())

        assert Mirror(window).describe()["percent"] is None


def test_a_locked_feature_offers_the_key_only_where_it_can_be_entered(qapp):  # noqa: F811
    asked = []
    with_key = Mirror(LockedCard("instant_replay", lambda: asked.append(True)))
    without = Mirror(LockedCard("instant_replay", None))
    buttons = with_key.describe()["buttons"]

    with_key.act(buttons[0]["id"], "press", None)

    assert asked == [True]
    assert [button["role"] for button in without.describe()["buttons"]] == ["primary"]
