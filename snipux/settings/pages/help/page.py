"""The Help page: the intro tour again, a lesson on each feature, and the
few things that are about Snipux itself."""

from __future__ import annotations

from PySide6.QtCore import QTimer, Signal

from .... import __version__, updates
from ....i18n import tr
from ....lessons import Lesson, model
from ....lessons.topics import LESSONS
from ....lessons.window import LessonWindow
from ....webui import dress
from ... import kit
from ...page import Page
from .keys import bound_keys

# Long enough for the lesson's window to be gone from the screen before a
# snip freezes it.
_GONE_MS = 250


class HelpPage(Page):
    identifier = "help"
    name = tr("Help")
    summary = tr("Short lessons on every part of Snipux.")
    icon = "list"
    search = (
        tr("How to use Snipux"),
        tr("Lessons"),
        tr("Check for updates"),
        tr("Send feedback…"),
    )
    tour_requested = Signal()
    update_requested = Signal()
    report_requested = Signal()
    # A lesson's Try it: one of `lessons.model`'s actions for `app` to start.
    try_requested = Signal(str)
    # A lesson's Try it that is a page of these Settings.
    page_requested = Signal(str)

    def build(self) -> None:
        self.lesson_window: LessonWindow | None = None
        self.tour_row = self._tour_row()
        self.update_row = self._update_row()
        self.feedback_row = self._feedback_row()
        self.section(tr("Getting started"), kit.Card(self.tour_row))
        self.lesson_buttons: dict[str, kit.Button] = {}
        self.section(
            tr("Lessons"), kit.Card(*[self._lesson_row(lesson) for lesson in LESSONS])
        )
        self.section(tr("About Snipux"), kit.Card(self.update_row, self.feedback_row))

    def _tour_row(self) -> kit.SettingRow:
        return self._action_row(
            tr("How to use Snipux"),
            tr("The short tour of everyday shortcuts, from the start."),
            tr("Show the tour"), self.tour_requested,
        )

    def _update_row(self) -> kit.SettingRow:
        return self._action_row(
            tr("Check for updates"),
            tr("You have {version}.", version=updates.shown(__version__)),
            tr("Check now"), self.update_requested,
        )

    def _feedback_row(self) -> kit.SettingRow:
        return self._action_row(
            tr("Send feedback…"),
            tr("Tell us what went wrong, or what is missing."),
            tr("Open form"), self.report_requested,
        )

    def _action_row(self, name: str, note: str, button_text: str, signal) -> kit.SettingRow:
        button = kit.Button(button_text)
        button.clicked.connect(signal)
        return kit.SettingRow(name, note, button)

    def _lesson_row(self, lesson: Lesson) -> kit.SettingRow:
        button = kit.Button(tr("Show me"), icon="play")
        button.setAccessibleName(lesson.title)
        button.clicked.connect(lambda _on=False, chosen=lesson: self.open_lesson(chosen))
        self.lesson_buttons[lesson.identifier] = button
        return kit.SettingRow(lesson.title, lesson.summary, button)

    def open_lesson(self, lesson: Lesson) -> None:
        """One lesson open at a time: another replaces it."""
        if self.lesson_window is not None:
            self.lesson_window.close()
        self.lesson_window = LessonWindow(lesson, lesson.steps(bound_keys(self.config_dir)))
        dress(self.lesson_window, "walk", window_has_the_keys=True)
        self.lesson_window.tried.connect(self._tried)
        self.lesson_window.show()
        self.lesson_window.raise_()
        self.lesson_window.activateWindow()

    def _tried(self, action: str) -> None:
        if action.startswith(model.PAGE_PREFIX):
            self.page_requested.emit(action.removeprefix(model.PAGE_PREFIX))
            return
        QTimer.singleShot(_GONE_MS, lambda: self.try_requested.emit(action))
