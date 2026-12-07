"""The player's window -- `docs/design/player` -- and an edit reaching a file.

Painting is exercised through `QWidget.grab()`, which runs a full
`paintEvent` into an offscreen pixmap -- the same technique the rest of the
suite uses, and the reason these pass with no display.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QMessageBox

from player_support import (
    _a_current_ffmpeg,  # noqa: F401 - a fixture
    _FakeExporter,
    _recording,
    _system_ffmpeg_is,
    exporting,  # noqa: F401 - a fixture
    qapp,  # noqa: F401 - a fixture
    windows,  # noqa: F401 - a fixture
)

from snipux import output
from snipux.design import tokens
from snipux.marks import MarkStore
from snipux.player import exporting as exporting_module
from snipux.player.canvas import VideoCanvas
from snipux.annotate import RowButton
from snipux.annotate.crop import Crop, CropBar, CropMode
from snipux.player.closeups.adding import AddingCloseUps
from snipux.player.edit import Edit
from snipux.player.export.formats import EXPORT_UNAVAILABLE
from snipux.player.exporting import Exporting
from snipux.player.footer import PlayerFooter
from snipux.player.hiding import HidingSensitive
from snipux.player.playback import Playback
from snipux.winchrome import WinWindow


class TestTheCanvas:
    def test_zoom_clamps_to_the_designs_range(self):
        canvas = VideoCanvas(MarkStore())
        low, high, _step = tokens.PlayerMetric.ZOOM_STEPS
        canvas.set_zoom(10)
        assert canvas.zoom == low
        canvas.set_zoom(500)
        assert canvas.zoom == high

    def test_a_frame_sets_the_source_size(self):
        canvas = VideoCanvas(MarkStore())
        canvas.set_frame(QImage(1017, 562, QImage.Format.Format_RGB32))
        assert canvas.source_size == QSize(1017, 562)

    def test_the_picture_is_centred(self):
        canvas = VideoCanvas(MarkStore())
        canvas.resize(900, 600)
        canvas.set_source_size(QSize(400, 300))
        rect = canvas.picture_rect()
        assert rect.center().x() == pytest.approx(450)
        assert rect.center().y() == pytest.approx(300)

    def test_nothing_is_drawn_without_a_size(self):
        canvas = VideoCanvas(MarkStore())
        canvas.resize(400, 300)
        assert canvas.picture_rect().isEmpty()
        canvas.grab()  # must not raise


class TestExportNamesNeverCollideWithTheSource:
    """`PRESERVE_ORIGINAL` -- the untrimmed original stays at its own path
    until the user explicitly overwrites it, which the export menu promises
    in so many words."""

    @staticmethod
    def _edit(tmp_path, monkeypatch, *, trimmed):
        source = tmp_path / "Recording from 2026-08-28 11-40-21.webm"
        source.write_bytes(b"stand-in")

        # The naming is pure path arithmetic on the edit; building the whole
        # window would need a decodable file and an event loop to say the
        # same thing.
        edit = Edit(source, MarkStore(), Crop())
        edit.trim.duration = 27.4
        edit.trim.start = 2.6 if trimmed else 0.0
        edit.trim.end = 22.8 if trimmed else 27.4
        return edit

    def test_a_trimmed_video_is_marked_as_a_different_clip(self, tmp_path, monkeypatch):
        edit = self._edit(tmp_path, monkeypatch, trimmed=True)
        assert edit.destination("mp4").name.endswith("(trimmed).mp4")

    def test_a_still_is_never_called_trimmed(self, tmp_path, monkeypatch):
        # One frame is not a trimmed clip, whatever the range says.
        edit = self._edit(tmp_path, monkeypatch, trimmed=True)
        assert "(trimmed)" not in edit.destination("frame").name
        assert edit.destination("frame").suffix == ".png"

    def test_an_untrimmed_export_keeps_the_plain_name(self, tmp_path, monkeypatch):
        edit = self._edit(tmp_path, monkeypatch, trimmed=False)
        assert edit.destination("mp4").name.endswith("11-40-21.mp4")

    def test_a_gif_is_named_as_a_gif(self, tmp_path, monkeypatch):
        # It was handed an .mp4 name, so ffmpeg wrote an H.264 file -- or
        # refused the GIF options outright -- and no GIF ever appeared.
        edit = self._edit(tmp_path, monkeypatch, trimmed=True)
        assert edit.destination("gif").name.endswith("(trimmed).gif")

    def test_an_export_is_never_the_recording_itself(self, tmp_path, monkeypatch):
        # A recording that is already an MP4 (gpu-screen-recorder writes
        # them), exported untrimmed as MP4: the plain name is the source's
        # own, and ffmpeg will not write the file it is reading.
        edit = self._edit(tmp_path, monkeypatch, trimmed=False)
        edit.path = edit.path.with_suffix(".mp4")
        edit.path.write_bytes(b"stand-in")

        destination = edit.destination("mp4")

        assert destination != edit.path
        assert destination.name.endswith("11-40-21 2.mp4")

    def test_a_second_export_does_not_overwrite_the_first(self, tmp_path, monkeypatch):
        edit = self._edit(tmp_path, monkeypatch, trimmed=True)
        first = edit.destination("mp4")
        first.write_bytes(b"already here")

        assert edit.destination("mp4") != first


class TestCopyFileGoesThroughOutput:
    """The player built its own QMimeData, which omitted the
    `x-special/gnome-copied-files` flavour `output.copy_file_to_clipboard`
    sets -- the only one Nautilus reads for a paste -- and left the URI
    unencoded. Every default filename has spaces in it, so a copied
    recording never pasted into a GNOME file manager.
    """

    def test_copy_file_calls_the_shared_helper(self, tmp_path, monkeypatch):
        recording = tmp_path / "Recording from 2026-08-28 11-40-21.webm"
        recording.write_bytes(b"stand-in")
        copied = []
        monkeypatch.setattr(output, "copy_file_to_clipboard", copied.append)

        canvas = VideoCanvas(MarkStore())
        edit = Edit(recording, canvas.store, canvas.crop)
        window = WinWindow("Snipux", size=tokens.PlayerMetric.WINDOW_MIN)
        footer = PlayerFooter(window)
        Exporting(
            edit, canvas, Playback(edit.trim, canvas),
            CropMode(canvas.crop, CropBar(canvas)), footer.status,
            AddingCloseUps(edit, canvas),
            HidingSensitive(edit, canvas, RowButton("Hide sensitive"), footer.status),
        ).copy_file()

        assert copied == [recording]


class _FakeDrop:
    """What `dragEnterEvent`/`dropEvent` read off a real drop event."""

    def __init__(self, path: Path):
        self._mime = QMimeData()
        self._mime.setUrls([QUrl.fromLocalFile(str(path))])
        self.accepted = False

    def mimeData(self) -> QMimeData:
        return self._mime

    def acceptProposedAction(self) -> None:
        self.accepted = True


def _accent_pixels(pixmap) -> int:
    image = pixmap.toImage()
    accent = QColor(tokens.Color.ACCENT)
    return sum(
        1
        for y in range(0, image.height(), 2)
        for x in range(0, image.width(), 2)
        if QColor(image.pixel(x, y)) == accent
    )


class TestTheVideoEditorOnItsOwn:
    """`PlayerWindow()` with no file: `snipux --video-editor`."""

    def test_it_opens_on_an_empty_state_with_nothing_to_export(self, windows):
        window = windows()

        assert window.title_label.text() == "Video Editor"
        assert window._pages.currentWidget() is window._empty
        assert window.footer_bar.open_button.isEnabled()
        for control in (window.footer_bar.copy_button, window.footer_bar.folder_button, window.footer_bar.export_button):
            assert not control.isEnabled()

    def test_the_empty_state_paints_its_open_button(self, windows):
        window = windows()
        window.resize(*tokens.PlayerMetric.WINDOW_MIN)

        assert _accent_pixels(window._empty.grab()) > 100

    def test_a_dropped_recording_fills_it(self, windows, tmp_path):
        window = windows()
        target = _recording(tmp_path)

        window.dropEvent(_FakeDrop(target))

        assert window.path == target
        assert window.title_label.text() == "clip.webm"
        assert window._pages.currentWidget() is window._editor
        assert window.footer_bar.export_button.isEnabled()

    def test_a_hovering_file_lights_the_drop_zone(self, windows, tmp_path):
        window = windows()

        window.dragEnterEvent(_FakeDrop(tmp_path / "clip.webm"))
        assert window._empty.drag_active

        window.dragLeaveEvent(None)
        assert not window._empty.drag_active

    def test_its_keys_do_nothing_with_nothing_open(self, windows):
        window = windows()

        QTest.keyClick(window, Qt.Key.Key_X)
        QTest.keyClick(window, Qt.Key.Key_M)

        assert window.edit.saved


class TestOpenAnotherRecording:
    """Open…, Ctrl+O and a drop load another recording into the window."""

    def test_ctrl_o_replaces_the_recording(self, windows, tmp_path, monkeypatch):
        window = windows(_recording(tmp_path, "first.webm"))
        second = _recording(tmp_path, "second.mp4")
        monkeypatch.setattr(
            QFileDialog, "getOpenFileName", lambda *a, **k: (str(second), "")
        )

        QTest.keyClick(window, Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier)

        assert window.path == second
        assert window.title_label.text() == "second.mp4"

    def test_the_footer_open_button_picks_a_file(self, windows, tmp_path, monkeypatch):
        window = windows(_recording(tmp_path, "first.webm"))
        second = _recording(tmp_path, "second.mkv")
        monkeypatch.setattr(
            QFileDialog, "getOpenFileName", lambda *a, **k: (str(second), "")
        )

        window.footer_bar.open_button.click()

        assert window.path == second

    def test_the_new_file_starts_untrimmed_with_its_sound_on(self, windows, tmp_path):
        window = windows(_recording(tmp_path, "first.webm"))
        window.state.duration, window.state.start, window.state.end = 20.0, 2.0, 15.0
        window.edit.muted = True
        window.edit.saved = True

        window.open_path(_recording(tmp_path, "second.webm"))

        assert (window.state.start, window.state.end, window.state.duration) == (0, 0, 0)
        assert window.edit.muted is False
        assert window.edit.saved is True

    def test_an_unsaved_trim_asks_before_it_is_discarded(self, windows, tmp_path, monkeypatch):
        first = _recording(tmp_path, "first.webm")
        window = windows(first)
        window.edit.touch()
        asked = []
        monkeypatch.setattr(
            QMessageBox,
            "question",
            lambda *a, **k: asked.append(True) or QMessageBox.StandardButton.Cancel,
        )

        window.open_path(_recording(tmp_path, "second.webm"))

        assert asked == [True]
        assert window.path == first
        assert window.edit.saved is False

    def test_confirming_discards_the_trim_and_opens_the_file(self, windows, tmp_path, monkeypatch):
        window = windows(_recording(tmp_path, "first.webm"))
        window.edit.touch()
        monkeypatch.setattr(
            QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard
        )
        second = _recording(tmp_path, "second.webm")

        window.open_path(second)

        assert window.path == second
        assert window.edit.saved is True

    def test_nothing_to_lose_means_no_question(self, windows, tmp_path, monkeypatch):
        window = windows(_recording(tmp_path, "first.webm"))
        monkeypatch.setattr(
            QMessageBox, "question", lambda *a, **k: pytest.fail("nothing to discard")
        )
        second = _recording(tmp_path, "second.webm")

        window.open_path(second)

        assert window.path == second

    def test_a_file_that_is_not_a_recording_is_refused(self, windows, tmp_path, monkeypatch):
        first = _recording(tmp_path, "first.webm")
        window = windows(first)
        warnings = []
        monkeypatch.setattr(
            QMessageBox, "warning", lambda parent, title, text: warnings.append(text)
        )
        picture = tmp_path / "shot.png"
        picture.write_bytes(b"")

        window.open_path(picture)

        assert window.path == first
        assert len(warnings) == 1 and "shot.png" in warnings[0]

    def test_not_while_an_export_is_writing(self, windows, tmp_path):
        first = _recording(tmp_path, "first.webm")
        window = windows(first)
        window.exporting.busy = True

        window.open_path(_recording(tmp_path, "second.webm"))

        assert window.path == first
        assert "export" in window.status.label.text().lower()


class TestAFileThatWillNotPlay:
    def test_an_empty_recording_says_it_is_empty(self, windows, tmp_path):
        window = windows(_recording(tmp_path, "empty.mp4"))

        window._on_unplayable("Could not open file")

        assert "recording is empty" in window.status.label.text()

    def test_a_damaged_recording_passes_on_qts_reason(self, windows, tmp_path):
        path = tmp_path / "damaged.mp4"
        path.write_bytes(b"not a video")
        window = windows(path)

        window._on_unplayable("Invalid data")

        assert window.status.label.text() == "Could not play this file: Invalid data"

    def test_it_cannot_be_exported_but_can_be_found(self, windows, tmp_path):
        window = windows(_recording(tmp_path, "empty.mp4"))

        window._on_unplayable("Could not open file")

        assert not window.footer_bar.export_button.isEnabled()
        assert not window.footer_bar.copy_button.isEnabled()
        assert window.footer_bar.folder_button.isEnabled()


def _trim(window, start=2.0, end=6.0, duration=10.0) -> None:
    window.state.duration = duration
    window.state.start, window.state.end = start, end
    window.edit.touch()


class TestAnEditReachesAFile:
    """The recordings Hyprland makes are MP4s, and the editor was built
    around GNOME's WebMs: its exports named the wrong file, or the source
    itself, and Copy handed over the recording the edit was made on."""

    def test_a_trim_is_written_to_a_new_file_beside_the_recording(
        self, windows, tmp_path, exporting
    ):
        source = _recording(tmp_path, "clip.mp4")
        window = windows(source)
        written = []
        window.exported.connect(written.append)
        _trim(window)

        window.exporting.run()

        exporter = _FakeExporter.made[0]
        assert exporter.source == source
        assert exporter.destination == tmp_path / "clip (trimmed).mp4"
        assert exporter.range == (2.0, 6.0)
        assert exporter.destination.exists()
        assert written == [str(exporter.destination)]
        assert source.read_bytes() == b""  # the recording is never written to

    def test_the_footer_goes_on_saying_where_the_edit_went(
        self, windows, tmp_path, exporting
    ):
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)

        window.exporting.run()
        # What the footer falls back to once the short-lived message goes.
        window._sync_chrome()

        assert window.status.label.text() == "Saved to clip (trimmed).mp4"
        assert "clip (trimmed).mp4" in window.status.path_label.toolTip()

        # A further edit is a different clip, and that file is not it.
        _trim(window, 3.0, 5.0)
        assert window.status.label.text() == "Edited — not exported"
        assert window.status.path_label.toolTip().endswith("clip.mp4")

    def test_copy_after_an_export_copies_the_export(self, windows, tmp_path, exporting):
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)
        window.exporting.run()

        window.exporting.copy_file()

        assert exporting == [tmp_path / "clip (trimmed).mp4"]

    def test_copy_over_an_unexported_trim_exports_it_first(
        self, windows, tmp_path, exporting
    ):
        # It copied the recording, untrimmed, and said "Copied".
        source = _recording(tmp_path, "clip.mp4")
        window = windows(source)
        _trim(window)

        window.exporting.copy_file()

        assert exporting == [tmp_path / "clip (trimmed).mp4"]
        assert window.edit.saved is True
        assert "copied" in window.status.label.text().lower()

    def test_copy_with_no_edit_copies_the_recording(self, windows, tmp_path, exporting):
        source = _recording(tmp_path, "clip.mp4")
        window = windows(source)

        window.exporting.copy_file()

        assert exporting == [source]
        assert _FakeExporter.made == []

    def test_a_failed_export_copies_nothing(self, windows, tmp_path, exporting):
        _FakeExporter.fail_with = "No space left on device"
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)

        window.exporting.copy_file()

        assert exporting == []
        assert window.edit.saved is False
        assert window.status.label.text() == "No space left on device"
        # And the next successful export does not copy behind the user's back.
        _FakeExporter.fail_with = None
        window.exporting.run()
        assert exporting == []

    def test_a_gif_is_written_as_a_gif(self, windows, tmp_path, exporting):
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)
        window.menus.choose_format("gif")

        window.exporting.run()

        assert _FakeExporter.made[0].format_id == "gif"
        assert _FakeExporter.made[0].destination == tmp_path / "clip (trimmed).gif"

    def test_an_mp4_recording_is_encoded_to_webm_not_renamed(
        self, windows, tmp_path, exporting
    ):
        source = _recording(tmp_path, "clip.mp4")
        window = windows(source)
        window.menus.choose_format("webm")

        window.exporting.run()

        assert _FakeExporter.made[0].format_id == "webm"
        assert _FakeExporter.made[0].destination == tmp_path / "clip.webm"

    def test_without_ffmpeg_an_mp4_recording_cannot_become_a_webm(
        self, windows, tmp_path, exporting, monkeypatch
    ):
        _system_ffmpeg_is(monkeypatch, None)
        window = windows(_recording(tmp_path, "clip.mp4"))
        window.menus.choose_format("webm")

        window.exporting.run()

        assert window.status.label.text() == EXPORT_UNAVAILABLE["webm"]
        assert not (tmp_path / "clip.webm").exists()

    def test_exporting_an_unedited_recording_writes_nothing(
        self, windows, tmp_path, exporting
    ):
        # Same container, nothing cut, sound left alone: the file asked for
        # is the file that is open. It used to be handed to ffmpeg as both
        # input and output, which failed with "Error opening output files".
        source = _recording(tmp_path, "clip.mp4")
        window = windows(source)

        window.exporting.run()

        assert _FakeExporter.made == []
        assert list(tmp_path.iterdir()) == [source]
        assert "clip.mp4" in window.status.label.text()

    def test_dropping_the_sound_is_an_edit_worth_a_file(
        self, windows, tmp_path, exporting
    ):
        source = _recording(tmp_path, "clip.mp4")
        window = windows(source)
        window.toggle_mute()

        window.exporting.run()

        exporter = _FakeExporter.made[0]
        assert exporter.muted is True
        assert exporter.destination == tmp_path / "clip 2.mp4"

    def test_ctrl_s_exports(self, windows, tmp_path, exporting):
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)

        QTest.keyClick(window, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)

        assert len(_FakeExporter.made) == 1

    def test_closing_while_exporting_asks_and_then_stops_it(
        self, windows, tmp_path, exporting, monkeypatch
    ):
        _FakeExporter.slow = True
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)
        window.exporting.run()
        exporter = _FakeExporter.made[0]
        assert window.has_unsaved_work and window.is_exporting
        window.show()
        answers = [
            QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Discard
        ]
        asked = []
        monkeypatch.setattr(
            QMessageBox, "question",
            lambda parent, title, *a, **k: (asked.append(title), answers.pop(0))[1],
        )

        window.close()
        assert window.isVisible() and not exporter.cancelled

        window.close()
        assert not window.isVisible() and exporter.cancelled
        assert asked == ["Stop exporting?"] * 2

    def test_an_export_of_work_already_saved_still_asks(
        self, windows, tmp_path, exporting
    ):
        # A second export of the same trim: nothing is dirty, and closing
        # killed ffmpeg part-way without a word.
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)
        window.exporting.run()
        assert not window.has_unsaved_work
        _FakeExporter.slow = True

        window.exporting.run()

        assert window.has_unsaved_work

    def test_discarding_the_work_stops_the_export(self, windows, tmp_path, exporting):
        _FakeExporter.slow = True
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)
        window.exporting.run()

        window.discard_unsaved_work()

        assert _FakeExporter.made[0].cancelled
        # And closing has nothing left to ask about.
        assert not window.has_unsaved_work

    def test_a_trim_changed_during_the_export_is_not_saved_by_it(
        self, windows, tmp_path, exporting
    ):
        _FakeExporter.slow = True
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)
        window.exporting.copy_file()
        _trim(window, 3.0, 5.0)

        _FakeExporter.made[0].finish()

        assert window.edit.saved is False
        assert window.edit.last_export is None
        assert exporting == [], "copied a clip that is not the one on screen"
        assert "changed since" in window.status.label.text()
        assert not window.is_exporting

    def test_without_ffmpeg_a_gif_is_written_by_snipux_itself(
        self, windows, tmp_path, exporting, monkeypatch
    ):
        made = []

        class _Gif(_FakeExporter):
            def __init__(
                self, source, destination, state, *, marks, crop, views, parent=None
            ):
                super().__init__(
                    source, destination, state, "gif",
                    muted=True, binary="", fps=15, marks=marks, parent=parent,
                )
                made.append(destination.suffix)

        _system_ffmpeg_is(monkeypatch, None)
        monkeypatch.setattr(exporting_module, "GifExporter", _Gif)
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)
        window.exporting.format = "gif"

        window.exporting.run()

        assert made == [".gif"]

    def test_closing_over_an_unexported_trim_asks_first(
        self, windows, tmp_path, exporting
    ):
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)
        window.show()
        asked = []
        window.opening.confirm_discard = lambda: asked.append(True) and False

        window.close()

        assert asked == [True]
        assert window.isVisible()

        window.opening.confirm_discard = lambda: True
        window.close()
        assert not window.isVisible()

    def test_closing_with_nothing_pending_does_not_ask(self, windows, tmp_path, exporting):
        window = windows(_recording(tmp_path, "clip.mp4"))
        window.show()
        window.opening.confirm_discard = lambda: pytest.fail("asked with nothing to lose")

        window.close()

        assert not window.isVisible()
