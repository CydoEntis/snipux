"""What Settings says of exports, and an export doing it."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QFileDialog

from player_support import (
    _FakeExporter,
    _recording,
    _system_ffmpeg_is,
    exporting,  # noqa: F401 - a fixture
    qapp,  # noqa: F401 - a fixture
    windows,  # noqa: F401 - a fixture
)

from snipux import setup_desktop
from snipux.design import mark, tokens
from snipux.player.export.ffmpeg.arguments import _KEPT
from snipux.settings import SettingsWindow
from snipux.webui.mirror import Mirror


def _trim(window) -> None:
    window.state.duration = 10.0
    window.state.start, window.state.end = 2.0, 6.0
    window.edit.touch()


@pytest.fixture
def edited(windows, tmp_path, exporting):
    window = windows(_recording(tmp_path, "clip.mp4"))
    _trim(window)
    return window


class TestWhereItGoes:
    def test_into_the_folder_chosen_which_is_made(self, edited, tmp_path):
        setup_desktop.save_export_folder(tmp_path / "Exports" / "2026")

        edited.exporting.run()

        assert (tmp_path / "Exports" / "2026" / "clip (trimmed).mp4").exists()

    def test_with_an_ending_of_ones_own(self, edited, tmp_path):
        setup_desktop.save_export_ending("final: v2/.")

        edited.exporting.run()

        assert _FakeExporter.made[0].destination == tmp_path / "clip final v2.mp4"

    def test_a_folder_that_cannot_be_is_said(self, edited, tmp_path):
        (tmp_path / "taken").write_text("a file")
        setup_desktop.save_export_folder(tmp_path / "taken")

        edited.exporting.run(ask=False)

        assert _FakeExporter.made == []
        assert not edited.status.is_good
        assert not edited.exporting.busy

    def test_another_is_chosen_from_the_footer(self, edited, tmp_path, monkeypatch):
        monkeypatch.setattr(
            QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path / "Clips")
        )

        setup_desktop.save_ask_where_to_export(False)

        edited.status.folderChangeWanted.emit()

        assert setup_desktop.load_export_folder() == tmp_path / "Clips"
        assert edited.status.outcome.path == tmp_path / "Clips" / "clip (trimmed).mp4"


class TestWhatIsMade:
    def test_the_quality_reaches_the_exporter(self, edited):
        setup_desktop.save_export_quality("small")

        edited.exporting.run()

        assert _FakeExporter.made[0].quality == "small"

    def test_every_encoder_has_every_quality(self):
        for kept in _KEPT.values():
            assert set(kept) == set(setup_desktop.EXPORT_QUALITIES)

    def test_the_button_follows_settings(self, edited):
        setup_desktop.save_export_format("gif")

        edited.exporting.follow_settings()

        assert edited.footer_bar.export_button.face == "Export GIF"

    def test_a_webm_is_not_promised_without_ffmpeg(self, edited, monkeypatch):
        _system_ffmpeg_is(monkeypatch, None)
        setup_desktop.save_export_format("webm")

        edited.exporting.follow_settings()

        assert edited.exporting.format == "mp4"


class TestWhileItRuns:
    def test_the_button_says_so_and_takes_no_second_press(self, edited):
        _FakeExporter.slow = True
        button = edited.footer_bar.export_button

        edited.exporting.run()

        assert button.face == "Exporting…"
        assert not button.main.isEnabled()

        _FakeExporter.made[0].finish()

        assert button.face == "Export MP4"
        assert button.main.isEnabled()

    def test_a_setting_changed_meanwhile_leaves_the_progress_up(self, edited):
        _FakeExporter.slow = True
        edited.exporting.run()

        edited.exporting.follow_settings()

        assert edited.status.progress == 0
        _FakeExporter.made[0].finish()


class TestAfterwards:
    def test_it_is_copied(self, edited, tmp_path, exporting):
        setup_desktop.save_after_export("copy")

        edited.exporting.run()

        assert exporting == [tmp_path / "clip (trimmed).mp4"]

    def test_its_folder_is_opened(self, edited):
        setup_desktop.save_after_export("folder")
        asked = []
        edited.exporting.folderWanted.connect(lambda: asked.append(True))
        edited.exporting.folderWanted.disconnect(edited.show_in_folder)

        edited.exporting.run()

        assert asked == [True]

    def test_the_footer_names_the_folder_and_has_the_path(self, edited, tmp_path):
        edited.exporting.run()

        shown = Mirror(edited).node(edited.status)

        assert shown["place"] == tmp_path.name
        assert shown["path"].endswith("clip (trimmed).mp4")
        assert [doing["id"] for doing in shown["doing"]] == ["folder", "copyPath"]


class TestThePageInSettings:
    @pytest.fixture
    def page(self, qapp):
        window = SettingsWindow()
        yield window.pages["editing"]
        window.close()

    def test_each_control_writes_its_own(self, page, tmp_path):
        page.format.buttons["gif"].click()
        page.files.buttons[True].click()
        page.folder._change(tmp_path)

        assert setup_desktop.load_export_format() == "gif"
        assert setup_desktop.load_editor_grid()
        assert setup_desktop.load_export_folder() == tmp_path

        page.folder.beside.click()

        assert setup_desktop.load_export_folder() is None

    def test_a_gif_has_no_quality_to_choose(self, page):
        assert page.quality.isEnabled()

        page.format.buttons["gif"].click()

        assert not page.quality.isEnabled()


def test_the_mark_is_drawn_in_the_accent(qapp):
    drawn = mark.render_mark(64, QColor("#3366ff"))

    assert drawn.format() == QImage.Format.Format_ARGB32_Premultiplied
    assert drawn.pixelColor(10, 10).name() == "#3366ff"
    assert mark.render_mark(64, QColor(tokens.Color.ACCENT)).pixelColor(10, 10) != QColor("#3366ff")
