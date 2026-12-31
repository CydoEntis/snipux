"""The Recording page of Settings."""

from __future__ import annotations

import json

import pytest
from PySide6.QtWidgets import QApplication

from camera_fakes import FRONT, USB, plug_in
from snipux import platform, setup_desktop
from snipux.design import theme
from snipux.settings.pages.recording import RecordingPage
from snipux.settings.writer import Writer


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def desk(monkeypatch):
    """A desktop that can do everything, whatever runs the tests."""
    monkeypatch.setattr(platform, "is_windows", lambda: False)
    monkeypatch.setattr(platform.current, "records_cursor", lambda: True)
    monkeypatch.setattr(platform.current, "input_watch_unavailable_reason", lambda: "")
    monkeypatch.setattr(platform.current, "places_windows", lambda: True)
    plug_in(monkeypatch)


@pytest.fixture
def page(tmp_path):
    """Built when first asked for, so a test can set things up first."""
    return lambda: RecordingPage(Writer(tmp_path))


def _stored(config_dir) -> dict:
    path = setup_desktop.config_path(config_dir)
    return json.loads(path.read_text()) if path.exists() else {}


def test_opening_it_writes_nothing(page, tmp_path):
    built = page()
    built.writer.flush()

    assert _stored(tmp_path) == {}


def test_the_defaults(page):
    built = page()

    assert built.finish.after.value() == "instant"
    assert built.finish.format.value() == "video"
    assert built.capture.frame_rate.value() == 30
    assert built.capture.cursor.value() is True
    assert built.capture.clicks.value() is True
    assert built.capture.keys.value() is False
    assert built.camera.camera.value() == ""
    assert built.camera.size.value() == "auto"
    assert built.camera.mirror.value() is True


class TestWhenARecordingFinishes:
    @pytest.mark.parametrize("after", ["save", "open"])
    def test_a_destination_is_saved_at_once(self, page, tmp_path, after):
        page().finish.after.buttons[after].click()

        assert _stored(tmp_path) == {"recording_after": after}

    def test_gif_is_saved_and_shows_as_saving(self, page, tmp_path):
        setup_desktop.save_recording_after("open", tmp_path)
        built = page()

        built.finish.format.buttons["gif"].click()

        assert setup_desktop.load_recording_after(tmp_path) == "gif"
        assert built.finish.after.value() == "save"
        assert "loops" in built.finish.format_row.description.text()
        assert built.saving.preview.text().endswith(".gif")

    def test_back_to_mp4_restores_the_destination(self, page, tmp_path):
        setup_desktop.save_recording_after("open", tmp_path)
        built = page()

        built.finish.format.buttons["gif"].click()
        built.finish.format.buttons["video"].click()

        assert setup_desktop.load_recording_after(tmp_path) == "open"
        assert built.finish.after.value() == "open"
        assert built.saving.preview.text().endswith(".mp4")

    def test_a_recorder_that_writes_webm_is_said_to(self, page, monkeypatch):
        monkeypatch.setattr(platform.current, "recording_extension", lambda: "webm")

        built = page()

        assert built.finish.format.buttons["video"].text() == "WebM"
        assert built.saving.preview.text().endswith(".webm")

    def test_another_destination_leaves_gif(self, page, tmp_path):
        setup_desktop.save_recording_after("gif", tmp_path)
        built = page()
        assert built.finish.format.value() == "gif"
        assert built.saving.preview.text().endswith(".gif")

        built.finish.after.buttons["instant"].click()

        assert setup_desktop.load_recording_after(tmp_path) == "instant"
        assert built.finish.format.value() == "video"
        assert built.saving.preview.text().endswith(".mp4")

    def test_clicking_save_while_gif_keeps_gif(self, page, tmp_path):
        setup_desktop.save_recording_after("gif", tmp_path)

        page().finish.after.buttons["save"].click()

        assert setup_desktop.load_recording_after(tmp_path) == "gif"


class TestCapture:
    def test_each_control_saves_only_its_own_key(self, page, tmp_path):
        built = page()

        built.capture.frame_rate.buttons[60].click()
        built.capture.cursor.toggle.click()
        built.capture.clicks.toggle.click()
        built.capture.keys.toggle.click()
        built.click_ring.size.buttons["large"].click()
        built.click_ring.colour.buttons["#ef4444"].click()

        assert _stored(tmp_path) == {
            "recording_frame_rate": 60,
            "recording_draw_cursor": False,
            "recording_clicks": False,
            "recording_keys": True,
            "click_ring_size": "large",
            "click_ring_colour": "#ef4444",
        }

    def test_a_frame_rate_of_its_own_is_kept_and_shown(self, page, tmp_path):
        setup_desktop.save_recording_frame_rate(15, tmp_path)

        rate = page().capture.frame_rate

        assert list(rate.buttons) == [15, 24, 30, 60, 0]
        assert rate.value() == 15

    def test_match_the_monitor_is_offered_last_and_saved(self, page, tmp_path):
        rate = page().capture.frame_rate

        assert rate.buttons[0].text() == "Match the monitor"
        rate.buttons[0].click()

        assert _stored(tmp_path)["recording_frame_rate"] == 0

    def test_linux_has_no_recorder_row(self, page):
        built = page()

        assert built.capture.recorder is None
        assert "30 frames" not in built.capture.frame_rate_row.description.text()


class TestWindowsRecorder:
    """Which recorder will record, said without waiting for the probe."""

    @pytest.fixture
    def windows(self, monkeypatch):
        monkeypatch.setattr(platform, "is_windows", lambda: True)
        monkeypatch.setattr(
            platform.current, "cursor_toggle_unavailable_reason", lambda: "Qt cannot"
        )

    def _answer(self, monkeypatch, found):
        from snipux.recording.windows.fast import probe

        monkeypatch.setattr(platform.current, "records_cursor", lambda: found.usable)
        probe.start(lambda: found)
        probe.result(5)

    def test_while_it_is_finding_out_it_says_so(self, page, windows, monkeypatch):
        from snipux.recording.windows.fast import probe

        monkeypatch.setattr(probe, "result", lambda wait=0.0: None)
        monkeypatch.setattr(probe, "start", lambda finder=None: None)

        built = page()

        assert "Finding out which recorder" in built.capture.recorder.row.description.text()

    def test_a_working_card_is_named(self, page, windows, monkeypatch):
        from snipux.recording.windows.fast import encoders, probe

        self._answer(monkeypatch, probe.Found("ffmpeg", (encoders.NVENC,)))

        built = page()

        assert built.capture.recorder.row.description.text() == (
            "Fast recorder: NVIDIA graphics card"
        )
        assert "30 frames" not in built.capture.frame_rate_row.description.text()
        assert built.capture.cursor.isEnabled()

    def test_without_ffmpeg_it_says_to_install_it_and_what_rate_to_expect(
        self, page, windows, monkeypatch
    ):
        from snipux.recording.windows.fast import probe

        self._answer(monkeypatch, probe.Found(None))

        built = page()

        assert "install ffmpeg" in built.capture.recorder.row.description.text()
        assert "Without ffmpeg, Windows records about 30 frames" in (
            built.capture.frame_rate_row.description.text()
        )
        assert not built.capture.cursor.isEnabled()
        assert built.capture.cursor.description.text() == "Qt cannot"

    def test_ffmpeg_with_no_working_encoder_is_said_too(self, page, windows, monkeypatch):
        from snipux.recording.windows.fast import probe

        self._answer(monkeypatch, probe.Found("ffmpeg"))

        built = page()

        assert "no graphics card encoder" in built.capture.recorder.row.description.text()
        assert "about 30 frames" in built.capture.frame_rate_row.description.text()

    def test_the_answer_arriving_later_updates_the_rows(self, page, windows, monkeypatch):
        from snipux.recording.windows.fast import encoders, probe

        answer = {"found": None}
        monkeypatch.setattr(probe, "result", lambda wait=0.0: answer["found"])
        monkeypatch.setattr(probe, "start", lambda finder=None: None)
        monkeypatch.setattr(platform.current, "records_cursor", lambda: answer["found"] is not None)
        built = page()
        assert not built.capture.cursor.isEnabled()

        answer["found"] = probe.Found("ffmpeg", (encoders.AMF,))
        built.capture.recorder._check()

        assert built.capture.recorder.row.description.text() == "Fast recorder: AMD graphics card"
        assert built.capture.cursor.isEnabled()


class TestCaptureCursor:
    def test_the_mouse_is_the_first_thing_asked_and_on(self, page):
        built = page()

        first = built.capture.cursor.parentWidget().layout().itemAt(0).widget()
        assert first is built.capture.cursor
        assert first.toggle.accessibleName() == "Record the mouse"
        assert built.capture.cursor.toggle.isChecked()

    @pytest.mark.parametrize("asked", ["mouse", "cursor", "pointer"])
    def test_it_is_found_by_any_of_its_names(self, page, asked):
        assert any(asked in text.lower() for text in type(page()).search)

    def test_a_cursor_that_cannot_be_chosen_says_why(self, page, monkeypatch):
        monkeypatch.setattr(platform.current, "records_cursor", lambda: False)
        monkeypatch.setattr(
            platform.current, "cursor_toggle_unavailable_reason", lambda: "No say here"
        )

        row = page().capture.cursor

        assert not row.isEnabled()
        assert row.description.text() == "No say here"

    def test_where_input_can_be_seen_there_is_no_badge(self, page):
        built = page()

        for row in (built.capture.clicks, built.capture.keys):
            assert row.isEnabled()
            assert row.badge is None

    def test_where_it_cannot_both_rows_say_so(self, page, monkeypatch):
        monkeypatch.setattr(
            platform.current, "input_watch_unavailable_reason", lambda: "no"
        )

        built = page()

        clicks, keys = built.capture.clicks, built.capture.keys
        for row in (clicks, keys):
            assert not row.isEnabled()
            assert row.badge.text() == "Wayland"
        assert "clicks" in clicks.description.text()
        assert "keys pressed" in keys.description.text()

    def test_the_accent_ring_swatch_follows_the_accent(self, page):
        built = page()
        try:
            theme.apply("#6aa8ff")
            built.restyle()

            swatch = built.click_ring.colour.buttons["accent"]
            assert swatch._colours == ("#6aa8ff",)
            assert built.click_ring.colour.value() == "accent"
        finally:
            theme.apply(None)


class TestCamera:
    def test_lists_every_camera_there_is(self, page, monkeypatch):
        plug_in(monkeypatch, FRONT, USB)

        group = page().camera
        group.look()
        dropdown = group.camera

        values = [dropdown.itemData(i) for i in range(dropdown.count())]
        assert values == ["", FRONT.id, USB.id]

    def test_a_chosen_camera_that_is_unplugged_still_shows_as_chosen(
        self, page, tmp_path, monkeypatch
    ):
        plug_in(monkeypatch, FRONT)
        setup_desktop.save_recording_camera(USB.id, tmp_path)

        group = page().camera
        dropdown = group.camera
        assert dropdown.value() == USB.id

        group.look()

        assert dropdown.value() == USB.id
        assert dropdown.currentText() == "Not connected"

    def test_what_is_chosen_here_is_saved(self, page, tmp_path, monkeypatch):
        plug_in(monkeypatch, FRONT)
        group = page().camera
        group.look()

        group.camera.setCurrentIndex(1)
        group.camera.activated.emit(1)
        group.size.buttons["small"].click()
        group.mirror.toggle.click()

        assert setup_desktop.load_recording_camera(tmp_path) == FRONT.id
        assert setup_desktop.load_camera_bubble_size(tmp_path) == "small"
        assert setup_desktop.load_camera_mirror(tmp_path) is False

    @pytest.mark.parametrize("places, warned", [(True, False), (False, True)])
    def test_the_note_warns_where_windows_cannot_be_placed(
        self, page, monkeypatch, places, warned
    ):
        monkeypatch.setattr(platform.current, "places_windows", lambda: places)

        note = page().camera.camera_row.description.text()

        assert ("cover" in note) is warned


class TestSaving:
    def test_folder_and_pattern_save_without_touching_the_stills(self, page, tmp_path):
        built = page()
        clips = str(tmp_path / "clips")

        built.saving.folder.setText(clips)
        built.saving.folder.changed.emit(clips)
        built.saving.filename.setText("Clip %Y")
        built.saving.filename.changed.emit("Clip %Y")
        built.writer.flush()

        assert _stored(tmp_path) == {
            "recording_folder": clips,
            "recording_filename_pattern": "Clip %Y",
        }

    def test_it_starts_on_what_is_stored(self, page, tmp_path):
        setup_desktop.save_recording_filename_pattern("Clip", tmp_path)

        built = page()

        assert built.saving.filename.text() == "Clip"
        assert built.saving.preview.text().endswith("Clip.mp4")
