"""Settings' window: its sidebar, search, and writing changes as they are
made."""

from __future__ import annotations

import json
import re

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSlider,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QScrollBar,
)

from snipux import setup_desktop
from snipux.design import theme
from snipux.app.updating import stages
from snipux.app.updating.status import UpdateStatus
from snipux.settings import SettingsWindow
from snipux.settings.kit import palette
from snipux.settings.versionbar import version_line

pytestmark = pytest.mark.usefixtures("gnome_conflict_check")


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(tmp_path):
    saved = []
    built = SettingsWindow(config_dir=tmp_path, on_saved=saved.append)
    built.told = saved
    yield built
    built.close()


def _stored(window) -> dict:
    path = setup_desktop.config_path(window.writer.config_dir)
    return json.loads(path.read_text()) if path.exists() else {}


class TestPages:
    def test_they_are_in_order(self, window):
        assert list(window.sidebar.buttons) == [
            "general", "shortcuts", "screenshots", "recording", "editing", "markup",
            "privacy", "ai", "help", "updates",
        ]

    def test_opens_on_general(self, window):
        assert window.current_page == "general"
        assert window.sidebar.buttons["general"].isChecked()

    def test_a_row_opens_its_page(self, window):
        window.sidebar.buttons["privacy"].click()

        assert window.current_page == "privacy"
        checked = [name for name, row in window.sidebar.buttons.items() if row.isChecked()]
        assert checked == ["privacy"]

    def test_opening_it_writes_nothing(self, window):
        window.close()

        assert _stored(window) == {}
        assert window.told == []

    def test_the_sidebar_is_the_designs_width_or_wider(self, window):
        assert window.sidebar.width() >= palette.SIDEBAR_W

    def test_a_page_is_made_when_it_is_first_opened(self, window):
        assert [page.identifier for page in window.pages.made] == ["general"]

        window.sidebar.buttons["privacy"].click()

        assert [page.identifier for page in window.pages.made] == ["general", "privacy"]

    def test_every_page_paints(self, window):
        for identifier in window.pages:
            window.show_page(identifier)
            assert not window.grab().isNull()


class TestSearch:
    def test_finds_a_setting_whatever_its_case(self, window):
        window.sidebar.search.setText("ACCENT")

        assert [row.entry.label for row in window.results.rows] == ["Accent color"]
        assert window.results.rows[0].entry.page == "general"
        assert window.results.count.text() == "1 setting"

    def test_highlights_no_page_while_searching(self, window):
        window.sidebar.search.setText("folder")

        assert not any(row.isChecked() for row in window.sidebar.buttons.values())

    def test_clicking_a_result_opens_its_page_and_empties_the_box(self, window):
        window.sidebar.search.setText("watermark")

        window.results.rows[0].click()

        assert window.current_page == "markup"
        assert window.sidebar.search.text() == ""

    def test_enter_opens_the_first_result(self, window):
        window.sidebar.search.setText("frame rate")

        QTest.keyClick(window.sidebar.search, Qt.Key.Key_Return)

        assert window.current_page == "recording"

    def test_escape_goes_back_to_the_page_that_was_open(self, window):
        window.show_page("shortcuts")
        window.sidebar.search.setText("tray")

        QTest.keyClick(window.sidebar.search, Qt.Key.Key_Escape)

        assert window.sidebar.search.text() == ""
        assert window.sidebar.buttons["shortcuts"].isChecked()

    def test_says_when_nothing_matches(self, window):
        window.sidebar.search.setText("zzzz")

        assert window.results.rows == []
        assert window.results.count.text() == "0 settings"


class TestInstantApply:
    def test_a_change_is_written_at_once_and_the_app_told_its_name(self, window):
        assert window.pages["general"].save("recents_style", "stack")

        assert _stored(window) == {"recents_style": "stack"}
        assert window.told == ["recents_style"]
        # A tick, with the word only for a screen reader.
        assert not window.status.isHidden()
        assert window.status.accessibleName() == "Saved"
        assert window.status.text.text() == ""

    def test_only_the_changed_key_is_written(self, window):
        # Written by the overlay while Settings is open.
        setup_desktop.save_last_tool("arrow", window.writer.config_dir)

        window.pages["general"].save("accent", "blue")

        assert _stored(window) == {"last_tool": "arrow", "accent": "blue"}

    def test_typing_is_written_once_it_stops(self, window):
        page = window.pages["screenshots"]

        page.save_later("filename_pattern", "a")
        page.save_later("filename_pattern", "ab")
        before = _stored(window)
        QTest.qWait(450)

        assert before == {}
        assert _stored(window) == {"filename_pattern": "ab"}
        assert window.told == ["filename_pattern"]

    def test_closing_writes_what_is_still_waiting(self, window):
        window.pages["screenshots"].save_later("filename_pattern", "typed then closed")

        window.close()

        assert _stored(window) == {"filename_pattern": "typed then closed"}

    def test_saving_now_drops_an_older_value_still_waiting(self, window):
        page = window.pages["screenshots"]
        page.save_later("filename_pattern", "old")

        page.save("filename_pattern", "new")
        window.writer.flush()

        assert _stored(window) == {"filename_pattern": "new"}

    def test_a_write_that_fails_says_so_and_stays_said(self, window):
        assert not window.pages["general"].apply("anything", lambda: False)

        status = window.status
        assert status.state_colour == palette.WARN
        assert "Could not save" in status.text.text()
        assert window.told == []

    def test_the_tick_goes_away_again(self, window):
        assert window.status.isHidden()
        window.pages["general"].save("accent", "blue")

        QTest.qWait(1600)

        assert window.status.isHidden()


def test_a_new_accent_recolours_the_window_at_once(tmp_path):
    window = SettingsWindow(
        config_dir=tmp_path, on_saved=lambda _name: theme.apply("#6aa8ff")
    )
    try:
        window.pages["general"].save("accent", "blue")

        assert "#6aa8ff" in window.styleSheet()
    finally:
        theme.apply(None)
        window.close()


class TestVersionLine:
    def test_is_snipuxs_own_version_and_nothing_else(self, monkeypatch):
        monkeypatch.delenv("SNIPUX_DEMO", raising=False)
        monkeypatch.setattr(
            "importlib.metadata.version", lambda name: "1.2.3" if name == "snipux" else "9"
        )

        assert version_line() == "Snipux 1.2.3"

    def test_demo_mode_leaves_the_version_out(self, monkeypatch):
        monkeypatch.setenv("SNIPUX_DEMO", "1")

        assert version_line() == "Snipux"


def test_every_control_says_what_it_is(window):
    kinds = (
        QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QLineEdit, QPlainTextEdit,
    )
    unnamed = [
        type(widget).__name__
        for kind in kinds
        for widget in window.findChildren(kind)
        # Qt's own pieces of a control are spoken as the control.
        if not widget.objectName().startswith("qt_")
        and not isinstance(widget, QScrollBar)
        and not isinstance(widget.parentWidget(), QLineEdit)
        and not widget.accessibleName()
        and not (isinstance(widget, QAbstractButton) and widget.text())
    ]

    assert unnamed == []


def test_no_text_in_the_window_names_a_ticket(window):
    texts = [window.windowTitle()]
    texts += [label.text() for label in window.findChildren(QLabel)]
    for button in window.findChildren(QAbstractButton):
        texts += [button.text(), button.toolTip()]

    assert [text for text in texts if re.search(r"\b[A-Z]{2,6}-\d+\b", text)] == []


class TestUpdates:
    @pytest.fixture
    def status(self):
        return UpdateStatus(None)

    def test_an_update_is_offered_at_the_foot_and_on_its_page(self, tmp_path, status):
        asked = []
        window = SettingsWindow(
            config_dir=tmp_path, update_status=status, on_check_updates=lambda: asked.append(1)
        )
        row = window.pages["updates"].update_row
        assert window.version_bar.update_button.isHidden()
        assert row.button.text() == "Check now"

        status.answered("99.0.0")
        status.note(stages.available("99.0.0"))

        assert window.version_bar.update_button.text() == "Update to 99.0.0"
        assert not window.version_bar.update_button.isHidden()
        assert "99.0.0" in row.label.text() and row.button.text() == "Update now"
        window.version_bar.update_button.click()
        row.button.click()
        assert asked == [1, 1]

    def test_it_waits_while_an_update_is_under_way(self, tmp_path, status):
        window = SettingsWindow(
            config_dir=tmp_path, update_status=status, on_check_updates=lambda: None
        )

        status.note(stages.downloading("99.0.0"))

        assert not window.version_bar.update_button.isEnabled()
        assert not window.pages["updates"].update_row.button.isEnabled()

    def test_the_button_says_how_the_update_is_going(self, tmp_path, status):
        window = SettingsWindow(
            config_dir=tmp_path, update_status=status, on_check_updates=lambda: None
        )
        button = window.version_bar.update_button
        status.answered("99.0.0")

        status.note(stages.downloading("99.0.0"))
        assert button.text() == "Downloading…"
        status.show_progress(45_000_000, 100_000_000)
        assert button.text() == "Downloading… 45%" and button.property("busy")
        assert window.pages["updates"].update_row.button.text() == "Downloading… 45%"
        assert "45.0 of 100.0 MB" in window.pages["updates"].update_row.description.text()
        status.note(stages.installing("99.0.0"))
        assert button.text() == "Installing…"
        status.note(stages.download_failed())
        assert button.text() == "Update to 99.0.0" and button.isEnabled()

    def test_the_version_opens_what_is_new(self, tmp_path):
        window = SettingsWindow(config_dir=tmp_path)
        assert window.version_bar.version_button.text() == version_line()

        window.version_bar.version_button.click()

        assert window.current_page == "updates"

    def test_there_is_no_row_with_nobody_to_ask(self, tmp_path):
        assert SettingsWindow(config_dir=tmp_path).pages["updates"].update_row.isHidden()


class TestHelpRows:
    def test_each_is_offered_only_with_someone_to_tell(self, tmp_path):
        bare = SettingsWindow(config_dir=tmp_path)
        asked = []
        wired = SettingsWindow(
            config_dir=tmp_path,
            on_report_problem=lambda: asked.append("report"),
            on_show_tour=lambda: asked.append("tour"),
        )
        for window in (bare, wired):
            window.show_page("help")

        for row in ("feedback_row", "tour_row"):
            getattr(wired.pages["help"], row).control.click()

        for row in ("feedback_row", "tour_row"):
            assert getattr(bare.pages["help"], row).isHidden()
        assert asked == ["report", "tour"]

    def test_a_lesson_opens_in_its_own_window(self, tmp_path):
        from snipux.lessons.topics import LESSONS

        window = SettingsWindow(config_dir=tmp_path)
        page = window.pages["help"]

        page.lesson_buttons[LESSONS[0].identifier].click()

        assert page.lesson_window.windowTitle() == LESSONS[0].title
        assert len(page.lesson_window.steps) == len(LESSONS[0].steps({}))
        page.lesson_window.close()

    def test_a_lessons_settings_step_opens_that_page(self, tmp_path):
        from snipux.lessons.topics import LESSONS

        window = SettingsWindow(config_dir=tmp_path)
        page = window.pages["help"]
        replay = next(lesson for lesson in LESSONS if lesson.identifier == "replay")
        page.open_lesson(replay)

        page.lesson_window.try_it()

        assert window.current_page == "recording"

    def test_any_other_try_it_goes_to_the_app(self, tmp_path, qapp):
        from PySide6.QtTest import QTest

        from snipux.lessons.topics import LESSONS

        tried = []
        window = SettingsWindow(config_dir=tmp_path, on_try_lesson=tried.append)
        window.pages["help"].open_lesson(LESSONS[0])

        window.pages["help"].lesson_window.try_it()
        QTest.qWait(400)

        assert tried == ["snip"]


class TestWhatTheAppDoesAboutIt:
    """A shortcut that failed to bind is tried again whenever the app is
    asked to, and says so, so it must be asked only about shortcuts."""

    def _asked(self, name) -> list[str]:
        from types import SimpleNamespace

        from snipux.app.controller import AppController

        asked: list[str] = []
        controller = SimpleNamespace(
            tray=SimpleNamespace(apply_settings=lambda: asked.append("tray")),
            saves_menu=SimpleNamespace(rebuild=lambda: asked.append("menu")),
            shortcut=SimpleNamespace(bind_if_changed=lambda: asked.append("bind")),
            editors=SimpleNamespace(follow_settings=lambda: None),
            replay=SimpleNamespace(on_settings_saved=lambda _name: None),
        )
        AppController._on_settings_saved(controller, name)
        return asked

    @pytest.mark.parametrize("name", ["shortcut", "record_shortcut", "steps_shortcut"])
    def test_a_shortcut_is_rebound(self, name):
        assert self._asked(name) == ["bind"]

    def test_the_tray_is_redrawn_for_its_own_toggles(self):
        assert self._asked("tray_toggles") == ["tray", "menu"]

    def test_anything_else_touches_neither(self):
        assert self._asked("filename_pattern") == []
