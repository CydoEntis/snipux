"""The lessons in Settings' Help: every step acted out on the app's own bars,
and Try it handing back something the app can start."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from snipux.lessons import model
from snipux.lessons.topics import LESSONS
from snipux.lessons.stage import Stage
from snipux.lessons.stage.scenes import KINDS, view_of
from snipux.lessons.window import LessonWindow

_KEYS = {
    model.SNIP_KEYS: "Control+Alt+S", model.RECORD_KEYS: "Control+Alt+R",
    model.DRAW_KEYS: None, model.REPLAY_KEYS: None, model.TEXT_KEYS: "Control+Alt+C",
}
_STEPS = [
    pytest.param(step, id=f"{lesson.identifier}-{index}")
    for lesson in LESSONS
    for index, step in enumerate(lesson.steps(_KEYS))
]
_STARTABLE = {model.SNIP, model.RECORD, model.EDITOR, *model.TOOLS}
_PAGES = {"privacy", "recording"}


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("step", _STEPS)
def test_every_step_has_words_a_picture_and_something_to_try(step):
    assert step.title and step.text
    assert step.scene.kind in KINDS
    action = step.action
    if action.startswith(model.PAGE_PREFIX):
        assert action.removeprefix(model.PAGE_PREFIX) in _PAGES
    else:
        assert action in _STARTABLE


@pytest.mark.parametrize("step", _STEPS)
def test_every_step_is_acted_out_on_screen(step):
    stage = Stage()
    stage.resize(640, 300)
    stage.show_scene(step.scene)
    frames = []
    for moment in (0.1, 0.5, 0.9):
        stage.set_time(moment)
        frames.append(stage.grab().toImage())

    assert all(not frame.isNull() for frame in frames)
    # It moves: the picture is not the same from start to end.
    assert frames[0] != frames[-1]


@pytest.mark.parametrize("step", _STEPS)
def test_the_pointer_presses_what_it_lights_up(step):
    view = view_of(step.scene)

    for _at, _lead, rect in view.lit:
        assert not rect.isEmpty()
        presses = [move for move in view.moves if move.press and rect.contains(move.to)]
        assert presses, f"nothing pressed inside {rect}"


def test_a_lesson_shows_the_users_own_keys():
    record = next(lesson for lesson in LESSONS if lesson.identifier == "record")

    first = record.steps({model.RECORD_KEYS: "Control+Shift+R"})[0]

    assert first.keys == ("Ctrl", "Shift", "R")
    assert record.steps({})[0].keys == ()


def test_try_it_hands_back_the_step_and_closes():
    window = LessonWindow(LESSONS[0], LESSONS[0].steps(_KEYS))
    tried = []
    window.tried.connect(tried.append)
    window.show()

    window.try_it()

    assert tried == [model.SNIP]
    assert not window.isVisible()


def test_next_walks_the_steps_and_done_closes():
    lesson = LESSONS[0]
    window = LessonWindow(lesson, lesson.steps(_KEYS))
    window.show()

    for _step in lesson.steps(_KEYS)[1:]:
        window.next_step()
    assert window.next_button.text() == "Done"
    assert window.back_button.isVisible()
    window.next_step()

    assert not window.isVisible()


def test_the_keys_show_under_the_words():
    lesson = LESSONS[0]
    window = LessonWindow(lesson, lesson.steps(_KEYS))

    shown = [window.keys.itemAt(i).widget() for i in range(window.keys.count())]

    assert [cap.text() for cap in shown if cap is not None] == ["Ctrl", "Alt", "S"]


def test_the_stage_is_drawn_in_the_scene_not_left_blank():
    stage = Stage()
    stage.resize(640, 300)
    stage.show_scene(LESSONS[0].steps(_KEYS)[1].scene)
    stage.set_time(0.5)
    picture = stage.grab().toImage()

    middle = QColor(picture.pixel(picture.width() // 2, picture.height() // 2))

    assert middle.lightness() > 40


class TestTheAppStartsIt:
    def _started(self, action: str) -> list[str]:
        from types import SimpleNamespace

        from snipux.app.controller import AppController

        started: list[str] = []
        controller = SimpleNamespace(
            start_capture=lambda: started.append("snip"),
            start_recording_capture=lambda: started.append("record"),
            open_editor=lambda: started.append("editor"),
            use_tool=lambda tool: started.append(f"tool:{tool}"),
        )
        AppController.try_from_lesson(controller, action)
        return started

    @pytest.mark.parametrize("action, started", [
        (model.SNIP, ["snip"]), (model.RECORD, ["record"]),
        (model.EDITOR, ["editor"]), ("measure", ["tool:measure"]), ("nonsense", []),
    ])
    def test_each_action(self, action, started):
        assert self._started(action) == started
