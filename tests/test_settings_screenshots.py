"""The Screenshots page of Settings."""

from __future__ import annotations

import json

import pytest
from PySide6.QtWidgets import QApplication

from snipux import setup_desktop
from snipux.settings.pages.screenshots import ScreenshotsPage
from snipux.settings.writer import Writer


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def _page(config_dir) -> ScreenshotsPage:
    writer = Writer(config_dir)
    page = ScreenshotsPage(writer)
    page.told, page.problems = [], []
    writer.saved.connect(page.told.append)
    writer.failed.connect(page.problems.append)
    return page


def _store(config_dir, **values) -> None:
    setup_desktop.config_path(config_dir).write_text(json.dumps(values))


def _stored(config_dir) -> dict:
    path = setup_desktop.config_path(config_dir)
    return json.loads(path.read_text()) if path.exists() else {}


def _shown(page) -> tuple[str, str]:
    return page.step.value(), page.finish.value()


class TestWhatIsShown:
    def test_with_nothing_stored_it_annotates_and_copies(self, tmp_path):
        page = _page(tmp_path)

        assert _shown(page) == ("annotate", "copy")
        assert page.shutter_sound.value() is False

    @pytest.mark.parametrize("after, saves, shown", [
        ("instant", False, ("finish", "copy")),
        ("instant", True, ("finish", "save")),
        ("edit", False, ("annotate", "copy")),
        ("edit", True, ("annotate", "copy")),
        ("save", False, ("annotate", "save")),
        ("review", False, ("review", "copy")),
    ])
    def test_each_stored_mode(self, tmp_path, after, saves, shown):
        _store(tmp_path, after_capture=after, instant_saves=saves)

        assert _shown(_page(tmp_path)) == shown

    @pytest.mark.parametrize("after, saves, shown", [
        ("instant", True, ("finish", "both")),
        # Copying already, so there is nothing to add.
        ("instant", False, ("finish", "copy")),
        ("edit", False, ("annotate", "copy")),
        ("save", False, ("annotate", "both")),
    ])
    def test_a_save_that_also_copies_is_both(self, tmp_path, after, saves, shown):
        _store(tmp_path, after_capture=after, instant_saves=saves, copy_on_save=True)

        assert _shown(_page(tmp_path)) == shown

    def test_the_dead_always_copy_key_is_not_read(self, tmp_path):
        _store(tmp_path, after_capture="instant", always_copy=True)

        assert _shown(_page(tmp_path)) == ("finish", "copy")

    def test_opening_it_writes_nothing(self, tmp_path):
        page = _page(tmp_path)
        page.writer.flush()

        assert _stored(tmp_path) == {}
        assert page.told == []


class TestChoosing:
    @pytest.mark.parametrize("step, finish, after, saves", [
        ("finish", "copy", "instant", False),
        ("finish", "save", "instant", True),
        ("annotate", "copy", "edit", False),
        ("annotate", "save", "save", False),
    ])
    def test_the_two_choices_make_a_mode(self, tmp_path, step, finish, after, saves):
        _store(tmp_path, after_capture="review")
        page = _page(tmp_path)

        page.step.buttons[step].click()
        page.finish.buttons[finish].click()

        assert setup_desktop.load_after_capture(tmp_path) == after
        assert setup_desktop.load_instant_saves(tmp_path) is saves

    @pytest.mark.parametrize("step, after, saves", [
        ("finish", "instant", True),
        ("annotate", "save", False),
    ])
    def test_both(self, tmp_path, step, after, saves):
        _store(tmp_path, after_capture="review")
        page = _page(tmp_path)

        page.step.buttons[step].click()
        page.finish.buttons["both"].click()

        assert setup_desktop.load_after_capture(tmp_path) == after
        assert setup_desktop.load_instant_saves(tmp_path) is saves
        assert setup_desktop.load_copy_on_save(tmp_path) is True
        assert _shown(_page(tmp_path)) == (step, "both")

    @pytest.mark.parametrize("finish", ["copy", "save"])
    def test_leaving_both_stops_the_extra_copy(self, tmp_path, finish):
        _store(tmp_path, after_capture="save", copy_on_save=True)
        page = _page(tmp_path)

        page.finish.buttons[finish].click()

        assert setup_desktop.load_copy_on_save(tmp_path) is False

    def test_the_note_says_what_enter_does_with_both(self, tmp_path):
        page = _page(tmp_path)

        page.finish.buttons["both"].click()

        assert page.finish_row.description.text() == (
            "Enter or Save copies the snip and saves it too."
        )

    def test_save_is_carried_to_finishing_right_away(self, tmp_path):
        _store(tmp_path, after_capture="save")
        page = _page(tmp_path)

        page.step.buttons["finish"].click()

        assert _stored(tmp_path) == {"after_capture": "instant", "instant_saves": True}

    def test_only_the_key_that_changed_is_written(self, tmp_path):
        page = _page(tmp_path)

        page.finish.buttons["save"].click()

        assert page.told == ["after_capture"]

    def test_copy_or_save_while_finishing_right_away(self, tmp_path):
        _store(tmp_path, after_capture="instant")
        page = _page(tmp_path)

        page.finish.buttons["save"].click()

        assert page.told == ["instant_saves"]

    def test_the_review_window_greys_finish_with_and_says_why(self, tmp_path):
        page = _page(tmp_path)

        page.step.buttons["review"].click()

        assert setup_desktop.load_after_capture(tmp_path) == "review"
        assert setup_desktop.load_review_window(tmp_path)
        assert not page.finish_row.isEnabled()
        assert "its own Copy and Save" in page.finish_row.description.text()

    def test_leaving_the_review_window_brings_finish_with_back(self, tmp_path):
        _store(tmp_path, after_capture="review")
        page = _page(tmp_path)

        page.step.buttons["annotate"].click()

        assert page.finish_row.isEnabled()
        assert "Enter always copies" in page.finish_row.description.text()

    def test_a_write_that_fails_is_reported(self, tmp_path, monkeypatch):
        monkeypatch.setattr(setup_desktop, "save_instant_saves", lambda *a, **k: False)
        page = _page(tmp_path)

        page.step.buttons["finish"].click()
        page.finish.buttons["save"].click()

        assert page.problems
        assert setup_desktop.load_instant_saves(tmp_path) is False

    def test_the_shutter_sound(self, tmp_path):
        page = _page(tmp_path)

        page.shutter_sound.toggle.click()

        assert setup_desktop.load_shutter_sound(tmp_path) is True
        assert page.told == ["shutter_sound"]


class TestSaving:
    def test_a_typed_filename_is_saved_once_typing_stops(self, tmp_path):
        page = _page(tmp_path)

        page.saving.append("-%S")
        page.writer.flush()

        assert setup_desktop.load_filename_pattern(tmp_path).endswith("-%S")
        assert page.told == ["filename_pattern"]

    def test_a_chosen_folder_is_saved(self, tmp_path, monkeypatch):
        chosen = str(tmp_path / "snips")
        monkeypatch.setattr(
            "PySide6.QtWidgets.QFileDialog.getExistingDirectory", lambda *a: chosen
        )
        page = _page(tmp_path)

        page.saving.choose.click()
        page.writer.flush()

        assert setup_desktop.load_save_folder(tmp_path) == tmp_path / "snips"
        assert page.told == ["save_folder"]

    def test_choosing_jpeg_saves_it_and_changes_the_preview(self, tmp_path):
        page = _page(tmp_path)
        assert page.file_type.quality_row.isHidden()

        page.file_type.format.buttons["jpg"].click()

        assert setup_desktop.load_screenshot_format(tmp_path) == "jpg"
        assert page.saving.preview.text().endswith(".jpg")
        assert not page.file_type.quality_row.isHidden()

        page.file_type.format.buttons["png"].click()
        assert page.saving.preview.text().endswith(".png")
        assert page.file_type.quality_row.isHidden()

    def test_a_stored_jpeg_is_shown(self, tmp_path):
        _store(tmp_path, screenshot_format="jpg", jpeg_quality=70)

        page = _page(tmp_path)

        assert page.file_type.format.value() == "jpg"
        assert page.file_type.quality.value() == 70
        assert not page.file_type.quality_row.isHidden()
        assert page.saving.preview.text().endswith(".jpg")

    def test_the_quality_is_saved_once_the_slider_rests(self, tmp_path):
        _store(tmp_path, screenshot_format="jpg")
        page = _page(tmp_path)

        page.file_type.quality.track.setValue(60)
        page.writer.flush()

        assert setup_desktop.load_jpeg_quality(tmp_path) == 60
        assert page.told == ["jpeg_quality"]

    def test_the_preview_is_a_png_path(self, tmp_path):
        page = _page(tmp_path)

        page.saving.append(" snip")

        assert page.saving.preview.text().endswith(" snip.png")


class TestTheDelayBeforeASnip:
    def test_it_shows_the_stored_countdown(self, tmp_path):
        _store(tmp_path, capture_delay="5s")

        assert _page(tmp_path).delay.value() == "5s"

    def test_picking_a_countdown_saves_it(self, tmp_path):
        page = _page(tmp_path)

        page.delay.buttons["10s"].click()

        assert _stored(tmp_path)["capture_delay"] == "10s"
