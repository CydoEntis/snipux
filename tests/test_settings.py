"""Tests for `snipux/settings/` -- the Settings window from
`docs/design/handoff-windows.md` section 2.
"""

from __future__ import annotations

import re

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QColor, QFocusEvent, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSlider,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QScrollBar,
)

from snipux import platform, setup_desktop
from snipux.design import tokens
from snipux.settings import SettingsWindow
from snipux.settings.conflict import HotkeyEventFilter
from snipux.settings.entrylist import EntryList
from snipux.settings.nav import version_line
from snipux.settings.rows import SwitchRow
from snipux.winchrome import Switch

# Whatever OS runs this, so it is the GNOME check these tests meet.
pytestmark = pytest.mark.usefixtures("gnome_conflict_check")


# An internal tracker id (SNX-105, PROJ-42, ...) reads as a leaked note to
# anyone outside the team maintaining this -- AC: none may appear in text a
# user of the running app can actually see.
_TICKET_ID = re.compile(r"\b[A-Z]{2,6}-\d+\b")


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # PySide6 needs a live QApplication to construct any QWidget, even
    # offscreen. Module-scoped, same as test_overlay.py's own.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestSettingsWindow:
    def _window(self, tmp_path, **kwargs):
        return SettingsWindow(config_dir=tmp_path, **kwargs)

    def test_is_the_size_the_design_specifies(self, tmp_path):
        window = self._window(tmp_path)

        assert window.width() == tokens.WinMetric.SETTINGS_W
        assert window.height() == tokens.WinMetric.SETTINGS_H

    def test_has_one_nav_row_per_settings_section(self, tmp_path):
        window = self._window(tmp_path)

        rows = window.nav.group.buttons()
        # "&&" is Qt's escape for a literal ampersand in a button label.
        assert [r.text().replace("&&", "&") for r in rows] == [
            label for _id, _icon, label in tokens.SETTINGS_NAV
        ]

    def test_capture_is_first_because_that_is_what_people_open_settings_for(self, tmp_path):
        window = self._window(tmp_path)

        assert window.nav.group.buttons()[0].text() == "Capture"
        assert window.nav.group.buttons()[0].isChecked()

    def test_opens_showing_the_stored_shortcut(self, tmp_path):
        setup_desktop.save_shortcut("Alt+Print", tmp_path)

        window = self._window(tmp_path)

        assert window.capture_pane.recorder.shortcut_value() == "Alt+Print"

    def test_after_capture_offers_three_behaviours_not_a_checkbox(self, tmp_path):
        # The old checkbox hid the other two entirely.
        window = self._window(tmp_path)

        assert len(window.capture_pane.after.buttons()) == len(tokens.AFTER_CAPTURE)

    def test_nothing_applies_until_save(self, tmp_path):
        window = self._window(tmp_path)
        window.capture_pane.recorder.set_shortcut("Control+Alt+K")

        assert setup_desktop.load_shortcut(tmp_path) == tokens.SHORTCUT_DEFAULT

    @staticmethod
    def _choose_after(window, identifier: str) -> None:
        """Pick an after-capture card by its id rather than its position:
        the list is ordered for reading, and that order is a display
        decision the rest of the app has no part in.
        """
        index = [row[0] for row in tokens.AFTER_CAPTURE].index(identifier)
        window.capture_pane.after.buttons()[index].setChecked(True)

    def test_save_commits_every_pane(self, tmp_path):
        window = self._window(tmp_path)
        window.capture_pane.recorder.set_shortcut("Control+Alt+K")
        self._choose_after(window, "review")
        window.capture_pane.instant_saves.switch.setChecked(True)
        window.saving_pane.snips.filename.setText("shot-%Y")
        window.annotation_pane.show_hints.switch.setChecked(True)

        window._save()

        assert setup_desktop.load_shortcut(tmp_path) == "Control+Alt+K"
        assert setup_desktop.load_after_capture(tmp_path) == "review"
        assert setup_desktop.load_instant_saves(tmp_path) is True
        assert setup_desktop.load_filename_pattern(tmp_path) == "shot-%Y"
        assert setup_desktop.load_hints_enabled(tmp_path) is True

    def test_instant_saves_is_off_by_default(self, tmp_path):
        # AC (SNX-111): an upgrading user who never touches this switch
        # must not have Instant capture start writing files instead of
        # copying -- opening with nothing stored must show it off.
        window = self._window(tmp_path)

        assert window.capture_pane.instant_saves.switch.isChecked() is False

    def test_instant_saves_label_names_the_choice_it_makes(self, tmp_path):
        # AC: the label must say what the switch does, not "always copy
        # to clipboard too" -- that described a setting nothing read.
        window = self._window(tmp_path)

        labels = [c.text() for c in window.capture_pane.instant_saves.findChildren(QLabel)]
        assert "Save instead of copying" in labels
        note = next(t for t in labels if t != "Save instead of copying")
        assert "Capture and finish" in note

    def test_an_old_dead_always_copy_value_does_not_leak_into_the_new_switch(self, tmp_path):
        # A config written while this setting was still inert (SNX-111)
        # must load without error, and must not be read as the new
        # preference -- the two keys mean different things.
        setup_desktop.config_path(tmp_path).write_text('{"always_copy": true}')

        window = self._window(tmp_path)

        assert window.capture_pane.instant_saves.switch.isChecked() is False

    def test_the_hint_bar_toggle_offers_the_preference_snx_65_turned_off(self, tmp_path):
        # AC: Settings offers the hint-bar preference SNX-65 turned off by
        # default -- opening with nothing stored must show it off, matching
        # `load_hints_enabled`'s own documented default.
        window = self._window(tmp_path)

        assert window.annotation_pane.show_hints.switch.isChecked() is False

    def test_the_hint_bar_description_says_what_it_does_not_why(self, tmp_path):
        # AC: the description names what the switch controls and how to see
        # it for one session, without citing the ticket that changed the
        # default -- that reasoning means nothing to a user reading Settings.
        window = self._window(tmp_path)

        # SwitchRow doesn't keep its note QLabel as a named attribute, so
        # find it the way a user would see it: the one other QLabel in the
        # row besides the title.
        labels = [c.text() for c in window.annotation_pane.show_hints.findChildren(QLabel)]
        note = next(t for t in labels if t != "Show the hint bar")

        assert "press ? in the overlay" in note
        assert "Esc discard ink" in note
        assert not _TICKET_ID.search(note)

    def test_the_hint_bar_toggle_reads_back_through_the_named_setting(self, tmp_path):
        setup_desktop.save_hints_enabled(True, tmp_path)

        window = self._window(tmp_path)

        assert window.annotation_pane.show_hints.switch.isChecked() is True

    def test_the_opening_tool_starts_on_the_pen(self, tmp_path):
        window = self._window(tmp_path)

        assert window.annotation_pane.opening_tool.value() == "pen"
        assert window.annotation_pane.opening_tool.text() == "Pen"

    def test_the_opening_tool_reads_back_what_was_stored(self, tmp_path):
        setup_desktop.save_default_tool("arrow", tmp_path)

        window = self._window(tmp_path)

        assert window.annotation_pane.opening_tool.value() == "arrow"

    def test_every_tool_the_bar_can_open_with_is_offered_and_no_other(self, tmp_path):
        window = self._window(tmp_path)

        offered = window.annotation_pane.opening_tool.values()

        assert offered == tokens.OPENING_TOOLS
        assert "eraser" not in offered and "eyedropper" not in offered
        assert tokens.OPENING_TOOL_NONE in offered

    def test_the_opening_tool_is_a_dropdown_listing_every_choice(self, tmp_path):
        window = self._window(tmp_path)

        window.annotation_pane.opening_tool.click()
        menu = window.annotation_pane.opening_tool.menu_widget()
        try:
            labels = [action.text() for action in menu.actions()]
            assert labels[0] == "Pen" and labels[-1] == "No tool"
            assert len(labels) == len(tokens.OPENING_TOOLS)
        finally:
            menu.close()

    def test_picking_an_opening_tool_is_an_unsaved_change_until_save(self, tmp_path):
        window = self._window(tmp_path)
        window.annotation_pane.opening_tool.click()
        menu = window.annotation_pane.opening_tool.menu_widget()

        menu.actions()[-1].trigger()  # No tool
        menu.close()

        assert window.changes.dirty
        assert setup_desktop.load_default_tool(tmp_path) == "pen"

        window._save()

        assert setup_desktop.load_default_tool(tmp_path) == tokens.OPENING_TOOL_NONE

    def test_save_calls_back_so_the_shortcut_can_be_rebound(self, tmp_path):
        # Remembering a shortcut is not binding it: GNOME only knows about
        # the binding it was told.
        called = []
        window = self._window(tmp_path, on_saved=lambda: called.append(True))

        window._save()

        assert called == [True]

    def test_save_refuses_a_taken_shortcut_on_windows(self, tmp_path, monkeypatch):
        # AC: a combination that is already taken is refused with a message
        # naming what holds it, rather than appearing to save.
        setup_desktop.save_shortcut("Control+Alt+S", tmp_path)
        called = []
        window = self._window(tmp_path, on_saved=lambda: called.append(True))
        window.capture_pane.recorder.set_shortcut("Control+Alt+K")
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: True))
        monkeypatch.setattr(
            platform.current,
            "find_shortcut_conflict",
            lambda s: "another application",
            raising=False,
        )
        warnings = []
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            lambda parent, title, text: warnings.append(text),
        )

        window._save()

        # Nothing committed and nothing rebound -- a refusal, not a save.
        assert setup_desktop.load_shortcut(tmp_path) == "Control+Alt+S"
        assert called == []
        assert len(warnings) == 1
        assert "another application" in warnings[0]
        assert "Control+Alt+K" in warnings[0]

    def test_an_unchanged_shortcut_never_blocks_the_other_settings(self, tmp_path, monkeypatch):
        # When the running app could not grab its own shortcut at startup,
        # the probe reports the saved combination as taken. Refusing then
        # made every Save a no-op -- watermark, hide list and all -- over a
        # shortcut the user had not touched.
        setup_desktop.save_shortcut("Control+Alt+S", tmp_path)
        window = self._window(tmp_path)
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: True))
        monkeypatch.setattr(
            platform.current,
            "find_shortcut_conflict",
            lambda s: "another application",
            raising=False,
        )
        warnings = []
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            lambda parent, title, text: warnings.append(text),
        )
        window.watermark_pane.text.field.setText("Mine")
        window.watermark_pane.text.field.textEdited.emit("Mine")

        window._save()

        assert warnings == []
        assert setup_desktop.load_watermark_text(tmp_path) == "Mine"
        assert setup_desktop.load_shortcut(tmp_path) == "Control+Alt+S"

    def test_save_calls_out_the_snipping_tool_by_name(self, tmp_path, monkeypatch):
        # AC: Win+Shift+S is called out as belonging to the Windows
        # Snipping Tool if the user tries it.
        window = self._window(tmp_path)
        window.capture_pane.recorder.set_shortcut("Shift+Super+S")
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: True))
        monkeypatch.setattr(
            platform.current,
            "find_shortcut_conflict",
            lambda s: "the Windows Snipping Tool",
            raising=False,
        )
        warnings = []
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            lambda parent, title, text: warnings.append(text),
        )

        window._save()

        assert "the Windows Snipping Tool" in warnings[0]

    def test_save_proceeds_when_windows_reports_no_conflict(self, tmp_path, monkeypatch):
        window = self._window(tmp_path)
        window.capture_pane.recorder.set_shortcut("Control+Alt+K")
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: True))
        monkeypatch.setattr(
            platform.current, "find_shortcut_conflict", lambda s: None, raising=False
        )

        window._save()

        assert setup_desktop.load_shortcut(tmp_path) == "Control+Alt+K"

    def test_the_footer_reports_unsaved_changes(self, tmp_path):
        window = self._window(tmp_path)
        assert "Everything saved" in window._dirty_label.text()

        window._mark_dirty()

        assert "Unsaved changes" in window._dirty_label.text()

    def test_saving_clears_the_dirty_state(self, tmp_path):
        window = self._window(tmp_path)
        window._mark_dirty()

        window._save()

        assert window._dirty_label.text() == "Settings saved"

    def test_saving_keeps_the_window_open(self, tmp_path):
        window = self._window(tmp_path)
        window.show()

        window._save()

        assert window.isVisible()

    def test_editing_after_a_save_replaces_the_confirmation(self, tmp_path):
        window = self._window(tmp_path)
        window._save()

        window._mark_dirty()

        assert window._dirty_label.text() == "Unsaved changes"

    def test_the_nav_rail_footer_wraps_rather_than_clips_the_version_line(self, tmp_path):
        # AC: not clipped at the width the panel gives it. The nav rail is
        # a fixed width (tokens.WinMetric.NAV_W) the label can't grow past,
        # so a version/Qt/platform line too long for one line at that width
        # must wrap onto another rather than being cut off mid-word, the
        # way the ticket's "Qt 6.11.0 - unknow" was.
        window = self._window(tmp_path)
        label = window.nav.version_label
        window.grab()  # a full paintEvent -- CLAUDE.md's offscreen pattern

        assert label.wordWrap() is True

        # Driven with a line deliberately too long for the rail, rather
        # than with whatever this machine's own version line happens to
        # be. `version_line()` varies by package version, Qt version and
        # session type -- "x11" is short enough to fit on one line, so
        # asserting that the real line overflows made this test pass or
        # fail by machine state, which is the thing SNX-126 went and
        # removed everywhere else.
        label.setText("Snipux 0.1.0 / Qt 6.11.0 · a session with a long name")
        window.grab()

        # Proves wrapping is load-bearing here, not just set and unused:
        # the text is wider than the width the rail actually granted the
        # label, so without word wrap this exact case would still clip.
        single_line_width = label.fontMetrics().horizontalAdvance(label.text())
        assert single_line_width > label.width()
        # And it genuinely wraps rather than clipping: laid out at the
        # width it has, it needs more than one line's height.
        assert label.heightForWidth(label.width()) > label.fontMetrics().height()

    def test_the_filename_preview_shows_a_real_path(self, tmp_path):
        window = self._window(tmp_path)

        window.saving_pane.snips.filename.setText("snip-%Y")

        preview = window.saving_pane.snips.preview.text()
        assert preview.endswith(".png")
        assert "snip-" in preview

    def test_review_window_reads_back_through_the_named_setting(self, tmp_path):
        # app asks "is the review window on"; Settings stores one of three
        # behaviours. The two must agree.
        window = self._window(tmp_path)
        self._choose_after(window, "review")

        window._save()

        assert setup_desktop.load_review_window(tmp_path) is True

    @staticmethod
    def _choose_recording_after(window, identifier: str) -> None:
        index = [row[0] for row in tokens.RECORDING_AFTER].index(identifier)
        window.saving_pane.recording_after.buttons()[index].setChecked(True)

    def test_recording_destination_round_trips_through_settings(self, tmp_path):
        # The point of the row: recording's destination could only be set on
        # the chooser, per-capture. There was no way to say what it should
        # default to.
        window = self._window(tmp_path)

        self._choose_recording_after(window, "save")
        window._save()

        assert setup_desktop.load_recording_after(tmp_path) == "save"

    def test_gif_can_be_the_default(self, tmp_path):
        window = self._window(tmp_path)

        self._choose_recording_after(window, "gif")
        window._save()

        assert setup_desktop.load_recording_after(tmp_path) == "gif"

    def test_recording_folder_and_pattern_round_trip(self, tmp_path):
        window = self._window(tmp_path)
        destination = tmp_path / "clips"

        window.saving_pane.recordings.folder.setText(str(destination))
        window.saving_pane.recordings.filename.setText("Clip %Y")
        window._save()

        assert setup_desktop.load_recording_folder(tmp_path) == destination
        assert setup_desktop.load_recording_filename_pattern(tmp_path) == "Clip %Y"

    def test_the_recording_preview_names_a_video_not_a_screenshot(self, tmp_path):
        # The recording pane's preview must be its own: sharing the stills
        # one is exactly how a video came to be named "Screenshot from
        # ....mp4", and a preview that showed .png would keep promising it.
        window = self._window(tmp_path)

        window.saving_pane.recordings.filename.setText("Clip %Y")

        preview = window.saving_pane.recordings.preview.text()
        assert preview.endswith(".mp4")
        assert "Clip " in preview
        assert preview != window.saving_pane.snips.preview.text()

    def test_the_recording_rows_do_not_disturb_the_stills_ones(self, tmp_path):
        # Two sets of folder/filename rows on one pane, and they must stay
        # independent -- the whole complaint was that recordings and stills
        # shared one.
        window = self._window(tmp_path)

        window.saving_pane.recordings.folder.setText(str(tmp_path / "clips"))
        window.saving_pane.recordings.filename.setText("Clip %Y")
        window._save()

        assert setup_desktop.load_save_folder(tmp_path) != (tmp_path / "clips")
        assert setup_desktop.load_filename_pattern(tmp_path) != "Clip %Y"

    def test_recording_rows_seed_from_the_stored_values(self, tmp_path):
        # AC: both new rows are seeded from setup_desktop's own loads, not
        # some independent default the window invents.
        setup_desktop.save_recording_frame_rate(24, tmp_path)
        setup_desktop.save_recording_draw_cursor(False, tmp_path)

        window = self._window(tmp_path)

        assert window.saving_pane.frame_rate.spin.value() == 24
        assert window.saving_pane.draw_cursor.switch.isChecked() is False

    def test_recording_rows_default_to_the_documented_values(self, tmp_path):
        window = self._window(tmp_path)

        assert window.saving_pane.frame_rate.spin.value() == tokens.RECORDING_FRAME_RATE_DEFAULT
        assert window.saving_pane.draw_cursor.switch.isChecked() is True

    def test_the_frame_rate_does_not_take_the_desktops_colours(self, tmp_path, qapp):
        # On a light system theme the digits came out black on this dark
        # window.
        before = qapp.palette()
        try:
            qapp.setPalette(QPalette(QColor("#f5f5f5")))
            window = SettingsWindow(config_dir=tmp_path)
            image = window.saving_pane.frame_rate.spin.grab().toImage()
        finally:
            qapp.setPalette(before)

        middle = image.height() // 2
        row = [
            QColor(image.pixel(x, y)).lightness()
            for x in range(4, image.width() // 2)
            for y in range(middle - 8, middle + 8)
        ]
        assert max(row) > 180, "digits are not light"
        assert sorted(row)[len(row) // 2] < 60, "ground is not dark"

    def test_changing_the_frame_rate_marks_the_window_dirty(self, tmp_path):
        window = self._window(tmp_path)

        window.saving_pane.frame_rate.spin.setValue(15)

        assert "Unsaved changes" in window._dirty_label.text()

    def test_changing_draw_cursor_marks_the_window_dirty(self, tmp_path):
        window = self._window(tmp_path)

        window.saving_pane.draw_cursor.switch.setChecked(False)

        assert "Unsaved changes" in window._dirty_label.text()

    def test_save_persists_the_recording_rows(self, tmp_path):
        window = self._window(tmp_path)
        window.saving_pane.frame_rate.spin.setValue(15)
        window.saving_pane.draw_cursor.switch.setChecked(False)

        window._save()

        assert setup_desktop.load_recording_frame_rate(tmp_path) == 15
        assert setup_desktop.load_recording_draw_cursor(tmp_path) is False

    def test_no_visible_text_in_the_window_names_a_ticket(self, tmp_path):
        # AC: a test fails if any user-facing string contains a ticket
        # identifier. Every pane is built eagerly in __init__ (see
        # _build_panes), so a single window instance covers all four,
        # including whichever isn't the one currently on top.
        window = self._window(tmp_path)

        texts = [window.windowTitle()]
        for label in window.findChildren(QLabel):
            texts.append(label.text())
        for button in window.findChildren(QAbstractButton):
            texts.append(button.text())
            texts.append(button.toolTip())

        offenders = [t for t in texts if t and _TICKET_ID.search(t)]
        assert offenders == []


class TestSettingsScrollbars:
    def test_the_panes_keep_the_apps_scrollbar(self, tmp_path):
        # The pane sets its own stylesheet, which would otherwise beat the
        # window's to its scrollbar.
        window = SettingsWindow(config_dir=tmp_path)

        style = window._stack.widget(0).styleSheet()

        assert "QScrollBar" in style
        assert "QScrollArea { background: transparent; }" in style

    def test_the_hide_list_text_boxes_keep_it_too(self, tmp_path):
        window = SettingsWindow(config_dir=tmp_path)

        style = window.hide_pane.lists["words"].text.styleSheet()

        assert "QScrollBar" in style
        assert "QPlainTextEdit" in style


class TestVersionLine:
    """`version_line()`, what the nav rail's footer shows."""

    def test_is_snipuxs_own_version_and_nothing_else(self, monkeypatch):
        # It carried the Qt version and the session type too, which read as
        # noise: "we shouldnt even show the QT version just snipux version".
        monkeypatch.setattr(
            "importlib.metadata.version", lambda name: "1.2.3" if name == "snipux" else "9"
        )

        assert version_line() == "Snipux 1.2.3"

    def test_demo_mode_leaves_the_version_out(self, monkeypatch):
        monkeypatch.setattr("importlib.metadata.version", lambda name: "1.2.3")
        monkeypatch.setenv("SNIPUX_DEMO", "1")

        assert version_line() == "Snipux"

    def test_the_footer_draws_no_border_of_its_own(self, tmp_path):
        # The rail's border rule used to reach the label and draw a hairline
        # down its right edge, inside the rail.
        window = SettingsWindow(config_dir=tmp_path)

        assert "border" not in window.nav.version_label.styleSheet()
        assert window.nav.version_label.parentWidget().objectName() == "navRail"


class TestASaveThatCannotWrite:
    """Every `setup_desktop.save_*` returns False rather than raising when
    the write fails. Settings discarded all ~24 of those returns, then set
    itself clean and closed -- so a read-only config directory lost every
    setting and said "Everything saved" while doing it.
    """

    @staticmethod
    def _window(tmp_path, monkeypatch):
        window = SettingsWindow(config_dir=tmp_path)
        warned = []
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            lambda *args, **kwargs: warned.append(args[1:3]),
        )
        return window, warned

    def test_the_window_stays_open_and_dirty(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            setup_desktop, "save_save_folder", lambda *a, **k: False
        )
        window, warned = self._window(tmp_path, monkeypatch)
        window.saving_pane.snips.folder.setText(str(tmp_path / "elsewhere"))
        window.changes.dirty = True

        window._save()

        assert window.isVisible() is False or not window.isHidden()
        assert window.changes.dirty is True, "a failed save must not look saved"
        assert warned, "the user has to be told the write failed"

    def test_it_names_the_file_it_could_not_write(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            setup_desktop, "save_filename_pattern", lambda *a, **k: False
        )
        window, warned = self._window(tmp_path, monkeypatch)
        window.saving_pane.snips.filename.setText("shot-%Y")

        window._save()

        assert warned
        assert "config.json" in warned[0][1]

    def test_a_save_that_works_stays_open_and_clears(self, tmp_path, monkeypatch):
        window, warned = self._window(tmp_path, monkeypatch)
        window.changes.dirty = True
        window.show()

        window._save()

        assert not warned
        assert window.changes.dirty is False
        assert window.isVisible()


class TestSavingOnlyWhatChanged:
    """Settings can sit open while the chooser, the overlay and the editor
    write the same file."""

    def test_a_save_leaves_what_was_changed_elsewhere_alone(self, tmp_path):
        window = SettingsWindow(config_dir=tmp_path)
        setup_desktop.save_recording_after("instant", tmp_path)
        setup_desktop.save_hide_list(["added by hand"], [], [], tmp_path)
        window.watermark_pane.text.field.setText("Mine")

        window._save()

        assert setup_desktop.load_watermark_text(tmp_path) == "Mine"
        assert setup_desktop.load_recording_after(tmp_path) == "instant"
        assert setup_desktop.load_hide_list(tmp_path)["words"] == ["added by hand"]

    def test_a_save_with_nothing_changed_writes_nothing(self, tmp_path):
        window = SettingsWindow(config_dir=tmp_path)

        window._save()

        assert not setup_desktop.config_path(tmp_path).exists()

    def test_a_choice_this_machine_cannot_show_survives_a_save(self, tmp_path):
        # No ffmpeg here (see the fixture above), so the GIF card is greyed
        # and another one is checked. That is not the user picking another.
        setup_desktop.save_recording_after("gif", tmp_path)
        window = SettingsWindow(config_dir=tmp_path)
        window.watermark_pane.text.field.setText("Mine")

        window._save()

        assert setup_desktop.load_recording_after(tmp_path) == "gif"

    def test_a_second_save_writes_a_value_changed_back(self, tmp_path):
        window = SettingsWindow(config_dir=tmp_path)
        window.watermark_pane.text.field.setText("Mine")
        window._save()

        window.watermark_pane.text.field.setText("")
        window._save()

        assert setup_desktop.load_watermark_text(tmp_path) == ""


class TestClosingWithUnsavedChanges:
    def _window(self, tmp_path, monkeypatch, answer):
        asked = []
        monkeypatch.setattr(
            QMessageBox, "question", lambda *args, **kwargs: asked.append(args[1]) or answer
        )
        window = SettingsWindow(config_dir=tmp_path)
        window.show()
        return window, asked

    def test_closing_asks_before_losing_them(self, tmp_path, monkeypatch):
        window, asked = self._window(tmp_path, monkeypatch, QMessageBox.StandardButton.Cancel)
        window.watermark_pane.text.field.setText("Mine")
        window._mark_dirty()

        window.close()

        assert asked == ["Discard changes?"]
        assert window.isVisible()
        window.changes.dirty = False
        window.close()

    def test_cancel_asks_once(self, tmp_path, monkeypatch):
        window, asked = self._window(tmp_path, monkeypatch, QMessageBox.StandardButton.Discard)
        window._mark_dirty()

        window._cancel()

        assert asked == ["Discard changes?"]
        assert not window.isVisible()

    def test_nothing_changed_closes_without_asking(self, tmp_path, monkeypatch):
        window, asked = self._window(tmp_path, monkeypatch, QMessageBox.StandardButton.Cancel)

        window.close()

        assert asked == []
        assert not window.isVisible()


class TestReportAProblem:
    def test_the_rail_offers_it_under_the_version(self, tmp_path):
        window = SettingsWindow(config_dir=tmp_path, on_report_problem=lambda: None)

        assert window.nav.report_button.text() == "Report a problem…"
        assert not window.nav.report_button.isHidden()

    def test_a_click_is_handed_to_the_controller(self, tmp_path):
        clicks = []
        window = SettingsWindow(config_dir=tmp_path, on_report_problem=lambda: clicks.append(1))

        window.nav.report_button.click()

        assert clicks == [1]

    def test_with_no_controller_it_is_not_offered(self, tmp_path):
        window = SettingsWindow(config_dir=tmp_path)

        assert window.nav.report_button.isHidden()


class TestShowTheTour:
    def test_a_click_is_handed_to_the_controller(self, tmp_path):
        clicks = []
        window = SettingsWindow(config_dir=tmp_path, on_show_tour=lambda: clicks.append(1))

        assert window.nav.tour_button.text() == "Show the tour"
        assert not window.nav.tour_button.isHidden()
        window.nav.tour_button.click()

        assert clicks == [1]

    def test_with_no_controller_it_is_not_offered(self, tmp_path):
        window = SettingsWindow(config_dir=tmp_path)

        assert window.nav.tour_button.isHidden()


class TestReachableWithoutAMouseOrAScreen:
    """What a screen reader says and what Tab reaches."""

    CONTROLS = (
        QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QLineEdit, QPlainTextEdit,
    )

    def test_every_control_says_what_it_is(self, tmp_path):
        window = SettingsWindow(config_dir=tmp_path)
        try:
            unnamed = [
                type(widget).__name__
                for kind in self.CONTROLS
                for widget in window.findChildren(kind)
                # Qt's own pieces of a control are spoken as the control.
                if not widget.objectName().startswith("qt_")
                and not isinstance(widget, QScrollBar)
                and not widget.accessibleName()
                and not (isinstance(widget, QAbstractButton) and widget.text())
            ]
        finally:
            window.close()

        assert unnamed == []

    def test_a_switch_is_named_by_its_row(self):
        row = SwitchRow("Show a tray icon", "Where the menu is", True)

        assert row.switch.accessibleName() == "Show a tray icon"
        assert row.switch.accessibleDescription() == "Where the menu is"

    def test_a_switch_shows_that_it_has_the_keyboard_and_not_a_click(self):
        class Focused(Switch):
            def hasFocus(self):
                return True

        switch = Focused()
        pictures = {}
        for reason in (Qt.FocusReason.MouseFocusReason, Qt.FocusReason.TabFocusReason):
            switch.focusInEvent(QFocusEvent(QEvent.Type.FocusIn, reason))
            pictures[reason] = switch.grab().toImage()

        clicked, tabbed = pictures.values()
        assert clicked != tabbed

    def test_a_list_row_is_edited_and_removed_from_the_keyboard(self):
        entries = EntryList("Add a word")
        entries.set_entries(["one", "two"])
        entries.show()
        row = entries._rows[0]
        row._frame.setFocus(Qt.FocusReason.TabFocusReason)
        QApplication.processEvents()
        if not row._frame.hasFocus():
            pytest.skip("this platform gives an offscreen window no focus")

        QTest.keyClick(row._frame, Qt.Key.Key_Return)
        assert row.is_editing()
        QTest.keyClick(row._editor, Qt.Key.Key_Escape)
        assert not row.is_editing()
        QTest.keyClick(row._frame, Qt.Key.Key_Delete)
        assert entries.entries() == ["two"]
        entries.close()
