"""The image editor and its file: opening one, saving and copying what is on
screen."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QMessageBox

from review_support import (
    make_image,
    qapp,  # noqa: F401 - a fixture
)

from snipux import output as output_module
from snipux import setup_desktop, shapes
from snipux.design import tokens
from snipux.review import ReviewWindow, saving
from snipux.review import window as review_module


class TestExport:
    def test_save_as_writes_a_real_png(self, tmp_path):
        window = ReviewWindow(make_image(120, 90))
        target = tmp_path / "chosen.png"

        assert window.save_as(target) == target
        reloaded = QImage(str(target))
        assert (reloaded.width(), reloaded.height()) == (120, 90)

    def test_save_as_adds_a_png_extension_when_none_was_typed(self, tmp_path):
        window = ReviewWindow(make_image())

        written = window.save_as(tmp_path / "no-extension")

        assert written == tmp_path / "no-extension.png"
        assert written.exists()

    def test_save_as_writes_the_format_the_name_asks_for(self, tmp_path):
        # It wrote PNG bytes into a file called .jpg.
        from PySide6.QtGui import QImageReader

        window = ReviewWindow(make_image(60, 40))

        path = window.save_as(tmp_path / "shot.jpg")

        assert path == tmp_path / "shot.jpg"
        assert bytes(QImageReader(str(path)).format()) == b"jpeg"

    def test_save_as_keeps_png_for_a_format_qt_cannot_write(self, tmp_path):
        window = ReviewWindow(make_image(60, 40))

        path = window.save_as(tmp_path / "shot.xyz")

        assert path == tmp_path / "shot.xyz.png"
        assert path.read_bytes().startswith(b"\x89PNG")

    def test_save_as_creates_a_missing_directory(self, tmp_path):
        window = ReviewWindow(make_image())
        target = tmp_path / "not" / "there" / "shot.png"

        assert window.save_as(target) == target

    def test_saving_clears_the_dirty_state_and_enables_the_folder_button(self, tmp_path):
        window = ReviewWindow(make_image())
        window._store.add(
            shapes.Pen(colour=QColor("#fff"), stroke_width=4, points=[QPointF(1, 1)])
        )
        assert "Edited" in window.status.label.text()

        window.save_as(tmp_path / "shot.png")

        assert "Saved" in window.status.label.text()
        assert window.footer_bar.folder_button.isEnabled()

    def test_copy_clears_the_dirty_state(self):
        window = ReviewWindow(make_image(64, 64))
        window._store.add(
            shapes.Pen(colour=QColor("#fff"), stroke_width=4, points=[QPointF(1, 1)])
        )

        window.copy()

        assert "Edited" not in window.status.label.text()

    def test_the_export_carries_the_ink(self, tmp_path):
        # Marks are already in image coordinates, so the export needs no
        # translation -- which is most of why the design puts them there.
        window = ReviewWindow(make_image(200, 200))
        window._store.add(
            shapes.Rectangle(
                colour=QColor("#ff0000"),
                stroke_width=8,
                start=QPointF(20, 20),
                end=QPointF(180, 180),
            )
        )

        target = window.save_as(tmp_path / "inked.png")

        reloaded = QImage(str(target))
        colours = {reloaded.pixelColor(x, 20).name() for x in range(20, 180)}
        assert "#ff0000" in colours, "the rectangle should be in the exported pixels"

    def test_the_button_asks_where_to_save(self, monkeypatch, tmp_path):
        chosen = tmp_path / "chosen.png"
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(chosen), "")
        )
        window = ReviewWindow(make_image())

        window.footer_bar.save_as_button.click()

        assert chosen.is_file()



class TestSave:
    """`save()` writes back to the file this snip already came from, in its
    own format -- unlike `save_as()`, which always writes PNG somewhere the
    user picks.
    """

    def test_writes_back_to_the_original_path_in_its_own_format(self, tmp_path):
        target = tmp_path / "photo.bmp"
        make_image(40, 30).save(str(target), "BMP")
        window = ReviewWindow(QImage(str(target)), saved_path=target)
        window._store.add(
            shapes.Pen(colour=QColor("#fff"), stroke_width=4, points=[QPointF(1, 1)])
        )

        result = window.save()

        assert result == target
        reloaded = QImage(str(target))
        assert (reloaded.width(), reloaded.height()) == (40, 30)
        assert "Saved" in window.status.label.text()

    def test_with_nothing_saved_yet_falls_through_to_save_as(self):
        window = ReviewWindow(make_image())
        calls = []
        window.save_as = lambda *a, **k: calls.append(True) or Path("/chosen.png")

        result = window.save()

        assert calls == [True]
        assert result == Path("/chosen.png")

    def test_on_a_format_qt_cannot_write_opens_save_as(self, tmp_path):
        # Per QImageWriter.supportedImageFormats(): this PySide6 reads GIF
        # but does not write it.
        target = tmp_path / "photo.gif"
        target.write_bytes(b"GIF89a")
        window = ReviewWindow(make_image(), saved_path=target)
        calls = []
        window.save_as = lambda *a, **k: calls.append(True) or Path("/chosen.png")

        result = window.save()

        assert calls == [True]
        assert result == Path("/chosen.png")

    def test_save_as_suggests_the_snips_folder_for_a_non_png_original(
        self, tmp_path, monkeypatch
    ):
        # save_as() always writes PNG -- suggesting the original GIF's own
        # path (where it just failed to write) would be a location the
        # dialog's "PNG image" filter can't actually save to.
        monkeypatch.setattr(setup_desktop, "load_save_folder", lambda: tmp_path)
        window = ReviewWindow(make_image(), saved_path=Path("/elsewhere/friend.gif"))

        assert saving.suggested_path(window.document_path) == tmp_path / "snip.png"

    def test_with_jpeg_chosen_save_as_starts_on_jpeg(self, tmp_path, monkeypatch):
        monkeypatch.setattr(setup_desktop, "load_screenshot_format", lambda cd=None: "jpg")
        monkeypatch.setattr(setup_desktop, "load_save_folder", lambda: tmp_path)

        assert saving.suggested_path(None) == tmp_path / "snip.jpg"
        assert saving.save_filters().startswith("JPEG image")
        assert saving.writable_path(tmp_path / "shot") == tmp_path / "shot.jpg"

    def test_save_as_suggests_the_original_path_for_a_jpeg(self, tmp_path):
        target = tmp_path / "shot.jpg"

        assert saving.suggested_path(target) == target

    def test_save_as_suggests_the_original_path_for_a_png(self, tmp_path):
        target = tmp_path / "shot.png"
        window = ReviewWindow(make_image(), saved_path=target)

        assert saving.suggested_path(window.document_path) == target


class _FakeDropEvent:
    """Stands in for a `QDropEvent`/`QDragEnterEvent`: `dragEnterEvent`/
    `dropEvent` only ever call `.mimeData()` and `.acceptProposedAction()`
    on it, and PySide6's own event constructors are fiddlier to build by hand
    than this window's own logic is worth testing through.
    """

    def __init__(self, mime_data: QMimeData):
        self._mime_data = mime_data
        self.accepted = False

    def mimeData(self) -> QMimeData:
        return self._mime_data

    def acceptProposedAction(self) -> None:
        self.accepted = True


def _file_drop(path: Path) -> _FakeDropEvent:
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path))])
    return _FakeDropEvent(mime)


class TestOpenPath:
    """`open_path` -- what a file dropped onto the review window does: load
    it in place of what the window currently shows, rather than opening a
    second window.
    """

    def test_replaces_the_image_and_retitles_the_window(self, tmp_path):
        window = ReviewWindow(make_image(100, 100))
        target = tmp_path / "dropped.png"
        make_image(50, 40).save(str(target), "PNG")

        window.open_path(target)

        assert window.title_label.text() == "dropped.png"
        assert window.title_detail.text() == "50 × 40"
        assert window._canvas._image.width() == 50

    def test_a_dropped_file_opens_it(self, tmp_path):
        window = ReviewWindow(make_image(100, 100))
        target = tmp_path / "dropped.png"
        make_image(30, 20).save(str(target), "PNG")

        window.dropEvent(_file_drop(target))

        assert window.title_label.text() == "dropped.png"
        assert window.title_detail.text() == "30 × 20"

    def test_drag_enter_accepts_a_local_file(self, tmp_path):
        window = ReviewWindow(make_image())
        event = _file_drop(tmp_path / "whatever.png")

        window.dragEnterEvent(event)

        assert event.accepted

    def test_a_non_image_file_is_rejected_with_its_message(self, tmp_path, monkeypatch):
        window = ReviewWindow(make_image(100, 100))
        warnings = []
        monkeypatch.setattr(
            QMessageBox, "warning", lambda parent, title, text: warnings.append(text)
        )
        target = tmp_path / "notes.txt"
        target.write_text("this is not an image")

        window.open_path(target)

        assert len(warnings) == 1
        assert "notes.txt" in warnings[0]
        # Nothing replaced -- still the original image, not an empty window.
        assert window._canvas._image.width() == 100

    def test_unsaved_ink_asks_before_it_is_discarded(self, tmp_path, monkeypatch):
        window = ReviewWindow(make_image(100, 100))
        window._store.add(
            shapes.Pen(colour=QColor("#fff"), stroke_width=4, points=[QPointF(1, 1)])
        )
        asked = []
        monkeypatch.setattr(
            QMessageBox,
            "question",
            lambda *a, **k: asked.append(True) or QMessageBox.StandardButton.Cancel,
        )
        target = tmp_path / "dropped.png"
        make_image(10, 10).save(str(target), "PNG")

        window.open_path(target)

        assert asked == [True]
        # Cancelled: the original snip and its ink are untouched.
        assert window.title_label.text() == "Unsaved snip"
        assert len(window._store) == 1

    def test_confirming_discards_the_old_ink_and_loads_the_new_image(self, tmp_path, monkeypatch):
        window = ReviewWindow(make_image(100, 100))
        window._store.add(
            shapes.Pen(colour=QColor("#fff"), stroke_width=4, points=[QPointF(1, 1)])
        )
        monkeypatch.setattr(
            QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard
        )
        target = tmp_path / "dropped.png"
        make_image(10, 10).save(str(target), "PNG")

        window.open_path(target)

        assert window.title_label.text() == "dropped.png"
        assert len(window._store) == 0

    def test_undo_redo_and_clear_operate_on_the_new_document(self, tmp_path):
        # The bar's Undo/Redo/Clear are connected straight to the old
        # MarkStore's bound methods in __init__ -- open_path() must rewire
        # them to the fresh store it creates, or they would keep acting on
        # a document this window no longer shows.
        window = ReviewWindow(make_image(100, 100))
        target = tmp_path / "dropped.png"
        make_image(10, 10).save(str(target), "PNG")

        window.open_path(target)
        window._store.add(
            shapes.Pen(colour=QColor("#000"), stroke_width=2, points=[QPointF(2, 2)])
        )
        assert len(window._store) == 1

        window._bar.undoRequested.emit()

        assert len(window._store) == 0


def _accent_pixels(pixmap) -> int:
    """How much of a grab is the accent -- the Open… button's fill."""
    image = pixmap.toImage()
    accent = QColor(tokens.Color.ACCENT)
    return sum(
        1
        for y in range(0, image.height(), 2)
        for x in range(0, image.width(), 2)
        if QColor(image.pixel(x, y)) == accent
    )


class TestTheImageEditorOnItsOwn:
    """`ReviewWindow()` with no image: `snipux --image-editor`. An empty
    state stands where the canvas goes, and Open…, Ctrl+O or a dropped
    file fills the window.
    """

    def test_it_opens_on_an_empty_state_with_nothing_to_copy_or_save(self):
        window = ReviewWindow()

        assert window.title_label.text() == "Image Editor"
        assert window._pages.currentWidget() is window._empty
        assert window.footer_bar.open_button.isEnabled()
        for button in (
            window.footer_bar.copy_button,
            window.footer_bar.save_button,
            window.footer_bar.save_as_button,
            window.footer_bar.folder_button,
        ):
            assert not button.isEnabled()

    def test_the_empty_state_paints_its_open_button(self):
        window = ReviewWindow()
        window.resize(tokens.WinMetric.REVIEW_W, tokens.WinMetric.REVIEW_H)

        assert _accent_pixels(window._empty.grab()) > 100

    def test_a_snip_still_opens_straight_onto_its_canvas(self):
        window = ReviewWindow(make_image(40, 30))

        assert window._pages.currentWidget() is window._canvas
        assert window.footer_bar.copy_button.isEnabled()

    def test_a_dropped_file_fills_the_empty_editor(self, tmp_path):
        window = ReviewWindow()
        target = tmp_path / "shared.png"
        make_image(60, 40).save(str(target), "PNG")

        window.dropEvent(_file_drop(target))

        assert window._pages.currentWidget() is window._canvas
        assert window.title_label.text() == "shared.png"
        assert window.footer_bar.copy_button.isEnabled()
        assert window.footer_bar.folder_button.isEnabled()

    def test_a_hovering_file_lights_the_drop_zone(self, tmp_path):
        window = ReviewWindow()

        window.dragEnterEvent(_file_drop(tmp_path / "shared.png"))
        assert window._empty.drag_active

        window.dragLeaveEvent(None)
        assert not window._empty.drag_active

    def test_the_empty_states_open_button_picks_a_file(self, tmp_path, monkeypatch):
        window = ReviewWindow()
        target = tmp_path / "picked.png"
        make_image(20, 10).save(str(target), "PNG")
        monkeypatch.setattr(
            QFileDialog, "getOpenFileName", lambda *a, **k: (str(target), "")
        )

        window._empty.open_button.click()

        assert window.title_label.text() == "picked.png"


class TestOpenAnotherImage:
    """Open… and Ctrl+O load another file into the same window."""

    def test_ctrl_o_replaces_the_image(self, tmp_path, monkeypatch):
        window = ReviewWindow(make_image(100, 100))
        target = tmp_path / "next.png"
        make_image(30, 20).save(str(target), "PNG")
        monkeypatch.setattr(
            QFileDialog, "getOpenFileName", lambda *a, **k: (str(target), "")
        )

        QTest.keyClick(window, Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier)

        assert window.title_label.text() == "next.png"
        assert window.title_detail.text() == "30 × 20"

    def test_the_footer_open_button_replaces_the_image(self, tmp_path, monkeypatch):
        window = ReviewWindow(make_image(100, 100))
        target = tmp_path / "next.png"
        make_image(30, 20).save(str(target), "PNG")
        monkeypatch.setattr(
            QFileDialog, "getOpenFileName", lambda *a, **k: (str(target), "")
        )

        window.footer_bar.open_button.click()

        assert window.title_label.text() == "next.png"

    def test_cancelling_the_dialog_keeps_the_image(self, monkeypatch):
        window = ReviewWindow(make_image(100, 100))
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: ("", ""))

        window.footer_bar.open_button.click()

        assert window.title_label.text() == "Unsaved snip"
        assert window._canvas._image.width() == 100


class TestNoSecondWatermark:
    """#69: the review window's bar has no watermark slot, and its exports
    stamp nothing. The snip it opens was exported by the overlay, stamped
    already if the watermark was on, so a second stamp could only double it.
    """

    def test_its_bar_has_no_watermark_slot(self):
        window = ReviewWindow(make_image())

        window._set_annotating(True)

        assert window._bar._watermark.isHidden()

    def test_its_export_is_not_stamped_even_with_the_watermark_on(self):
        from snipux import setup_desktop
        from snipux.overlay import watermarking

        setup_desktop.save_watermark_text("acme")
        watermarking.watermark_session.enabled = True
        window = ReviewWindow(make_image())

        assert window._canvas.rendered_image() == make_image()


class TestCopyGoesThroughOutput:
    """Copy from this window used to call `QClipboard.setImage` itself.

    That skipped `output.copy_image_to_clipboard`, which also settles the
    clipboard and hands the image to `wl-copy` -- the only reason a copied
    snip survives Snipux exiting on Wayland. Every other Copy in the app
    went through it; this one silently did not.
    """

    def test_copy_uses_the_shared_clipboard_helper(self, monkeypatch):
        copied = []
        monkeypatch.setattr(review_module.output, "copy_image_to_clipboard", copied.append)
        window = ReviewWindow(make_image(40, 30))

        window.copy()

        assert len(copied) == 1
        assert copied[0].size() == window._canvas.rendered_image().size()

    def test_the_helper_is_the_one_output_defines(self):
        # Guards the import itself: a module-local rebinding would satisfy
        # the test above while still bypassing wl-copy in the real app.
        assert review_module.output is output_module
