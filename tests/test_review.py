"""Tests for `snipux/review.py` -- the review window from
`docs/design/handoff-windows.md` section 3.

The load-bearing claim these protect is that Annotate mode is not a second
editor: it drives the overlay's own `FloatingBar` and the same `MarkStore`,
and the only differences the design allows are the missing capture chip and
the `Done` trailing action.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from PyQt6.QtCore import QEvent, QMimeData, QPointF, Qt, QUrl
from PyQt6.QtGui import QColor, QFont, QImage, QMouseEvent, QPainter
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox

from snipux import output as output_module
from snipux import setup_desktop, shapes
from snipux.design import tokens
from snipux.marks import MarkStore, session_styles
from snipux.review import ReviewWindow, saving
from snipux.review import window as review_module
from snipux.review.canvas import ImageCanvas
from snipux.toolbar import FloatingBar


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def make_image(width=800, height=600) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(0x336699)
    return image


def _press(widget, x, y):
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtCore import QEvent, QPointF
    return QMouseEvent(
        QEvent.Type.MouseButtonPress, QPointF(x, y), QPointF(x, y),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )


def _move(widget, x, y):
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtCore import QEvent, QPointF
    return QMouseEvent(
        QEvent.Type.MouseMove, QPointF(x, y), QPointF(x, y),
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )


def _release(widget, x, y):
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtCore import QEvent, QPointF
    return QMouseEvent(
        QEvent.Type.MouseButtonRelease, QPointF(x, y), QPointF(x, y),
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )


class TestChrome:
    def test_is_the_size_the_design_specifies(self):
        window = ReviewWindow(make_image())

        assert window.width() == tokens.WinMetric.REVIEW_W
        assert window.height() == tokens.WinMetric.REVIEW_H

    def test_the_title_bar_names_the_file_and_its_pixel_size(self, tmp_path):
        window = ReviewWindow(make_image(1377, 936), saved_path=tmp_path / "shot.png")

        assert window.title_label.text() == "shot.png"
        assert window.title_detail.text() == "1377 × 936"

    def test_an_unsaved_snip_says_so_rather_than_naming_a_file(self):
        window = ReviewWindow(make_image())

        assert window.title_label.text() == "Unsaved snip"


class TestStatusAndPath:
    def test_a_saved_snip_reads_saved(self, tmp_path):
        window = ReviewWindow(make_image(), saved_path=tmp_path / "shot.png")

        assert "Saved" in window.footer_bar.status.text()

    def test_a_copied_snip_says_it_is_not_on_disk(self):
        # The distinction that matters: a copied snip is one clipboard write
        # away from being gone.
        window = ReviewWindow(make_image())

        assert "not saved" in window.footer_bar.status.text().lower()

    def test_paths_under_home_are_shown_relative_to_it(self):
        path = Path.home() / "Pictures" / "snipux" / "shot.png"

        displayed = output_module.display_path(path)

        assert displayed == f"~{os.sep}Pictures{os.sep}snipux{os.sep}shot.png"

    def test_the_displayed_path_uses_one_separator_throughout(self):
        # This test used to normalise backslashes to forward slashes before
        # comparing, with a comment calling the mix expected -- so it passed
        # while the footer mixed the two separators in one path on Windows. `_display_path` hardcoded "~/" and let
        # `relative_to()` supply the platform's own separator for the rest,
        # spelling one path two ways in the label whose only job is saying
        # where the file is.
        displayed = output_module.display_path(
            Path.home() / "Pictures" / "snipux" / "shot.png"
        )

        foreign = "/" if os.sep == "\\" else "\\"
        assert foreign not in displayed

    def test_show_in_folder_is_disabled_until_there_is_a_file(self, tmp_path):
        assert not ReviewWindow(make_image()).footer_bar.folder_button.isEnabled()
        assert ReviewWindow(
            make_image(), saved_path=tmp_path / "shot.png"
        ).footer_bar.folder_button.isEnabled()


class TestZoomCluster:
    """The canvas's top-right zoom control.

    It shipped as a plain `Badge`: the "−" and "+" were characters inside
    one QLabel's text with nothing behind them. `ImageCanvas.set_zoom()`
    was fully implemented and *nothing in the app ever called it*, so the
    control the handoff specifies as interactive (minus / percentage /
    plus, 60-160% in steps of 20) read "100%" and did nothing for the
    whole life of the window. These tests are about the picture actually
    changing, not the number.
    """

    def test_clicking_plus_actually_enlarges_the_drawn_image(self):
        window = ReviewWindow(make_image(400, 300))
        window.resize(1000, 700)
        before = window._canvas.document_rect().width()

        QTest.mouseClick(window._zoom_badge._plus, Qt.MouseButton.LeftButton)

        assert window._canvas.zoom == 120
        assert window._canvas.document_rect().width() > before

    def test_clicking_minus_actually_shrinks_the_drawn_image(self):
        window = ReviewWindow(make_image(400, 300))
        window.resize(1000, 700)
        before = window._canvas.document_rect().width()

        QTest.mouseClick(window._zoom_badge._minus, Qt.MouseButton.LeftButton)

        assert window._canvas.zoom == 80
        assert window._canvas.document_rect().width() < before

    def test_it_steps_by_the_amount_the_design_specifies(self):
        _low, _high, step = tokens.WinMetric.ZOOM_STEPS
        window = ReviewWindow(make_image())
        start = window._canvas.zoom

        QTest.mouseClick(window._zoom_badge._plus, Qt.MouseButton.LeftButton)

        assert window._canvas.zoom == start + step

    def test_it_clamps_at_both_ends_of_the_designed_range(self):
        low, high, _step = tokens.WinMetric.ZOOM_STEPS
        window = ReviewWindow(make_image())

        for _ in range(20):
            QTest.mouseClick(window._zoom_badge._minus, Qt.MouseButton.LeftButton)
        assert window._canvas.zoom == low

        for _ in range(40):
            QTest.mouseClick(window._zoom_badge._plus, Qt.MouseButton.LeftButton)
        assert window._canvas.zoom == high

    def test_the_percentage_follows_the_canvas(self):
        window = ReviewWindow(make_image())

        QTest.mouseClick(window._zoom_badge._plus, Qt.MouseButton.LeftButton)

        assert window._zoom_badge._percent.text() == f"{window._canvas.zoom}%"

    def test_each_end_dims_when_there_is_nowhere_further_to_go(self):
        low, high, _step = tokens.WinMetric.ZOOM_STEPS
        window = ReviewWindow(make_image())

        for _ in range(20):
            QTest.mouseClick(window._zoom_badge._minus, Qt.MouseButton.LeftButton)
        assert window._zoom_badge._minus._enabled_look is False
        assert window._zoom_badge._plus._enabled_look is True

        for _ in range(40):
            QTest.mouseClick(window._zoom_badge._plus, Qt.MouseButton.LeftButton)
        assert window._zoom_badge._plus._enabled_look is False
        assert window._zoom_badge._minus._enabled_look is True

    def test_zooming_repaints_the_canvas_differently(self):
        # The strongest form of the assertion: not "the number changed" but
        # "the pixels did". A canvas that tracked zoom without redrawing
        # would satisfy every test above and still look frozen.
        window = ReviewWindow(make_image(200, 150))
        window.resize(900, 700)
        before = window._canvas.grab().toImage()

        QTest.mouseClick(window._zoom_badge._plus, Qt.MouseButton.LeftButton)
        after = window._canvas.grab().toImage()

        assert before != after


class TestBadges:
    def test_the_badge_carries_the_real_pixel_size(self):
        window = ReviewWindow(make_image(1377, 936))

        assert "1377 × 936" in window._dimension_badge.text()

    def test_one_mark_is_singular(self):
        window = ReviewWindow(make_image())
        window._store.add(
            shapes.Pen(colour=QColor("#fff"), stroke_width=4, points=[QPointF(1, 1)])
        )

        assert "1 mark" in window._dimension_badge.text()
        assert "1 marks" not in window._dimension_badge.text()

    def test_several_marks_are_plural(self):
        window = ReviewWindow(make_image())
        for _ in range(3):
            window._store.add(
                shapes.Pen(colour=QColor("#fff"), stroke_width=4, points=[QPointF(1, 1)])
            )

        assert "3 marks" in window._dimension_badge.text()

    def test_no_marks_means_no_mark_clause_at_all(self):
        window = ReviewWindow(make_image())

        assert "mark" not in window._dimension_badge.text()


class TestAnnotateMode:
    """The design's central constraint: this reveals the overlay's own bar,
    and must not become a second editor.
    """

    def test_it_uses_the_overlays_own_floating_bar(self):
        window = ReviewWindow(make_image())

        assert isinstance(window._bar, FloatingBar)

    def test_the_bar_is_hidden_until_annotate_is_pressed(self):
        window = ReviewWindow(make_image())
        assert not window._bar.isVisibleTo(window)

        window._set_annotating(True)

        assert window._bar.isVisibleTo(window)

    def test_the_button_becomes_done_editing(self):
        window = ReviewWindow(make_image())

        window._set_annotating(True)

        assert window._annotate_button.text() == "Done editing"

    def test_there_is_no_capture_mode_chip(self):
        # Nothing left to capture, so the chip the overlay carries is absent
        # -- one of exactly two differences the design permits.
        window = ReviewWindow(make_image())

        assert not window._bar._chip.isVisibleTo(window._bar)

    def test_the_trailing_action_is_done_not_save(self):
        # The footer already owns the exports.
        window = ReviewWindow(make_image())

        assert window._bar._trailing == "done"

    def test_its_bar_does_not_drag(self):
        # The overlay's bar can be dragged (#50), because over a selection
        # the size of a monitor it has nowhere else to go. This one is laid
        # out at the canvas floor, which the fitted image keeps a margin
        # from, and is never placed over a selection -- so it has nothing a
        # drag could be clamped to, and a press on its surface stays still.
        window = ReviewWindow(make_image())
        window._set_annotating(True)
        bar = window._bar
        bar.resize(bar.sizeHint())
        bar.layout().activate()
        before = bar.pos()
        grip = QPointF(bar.width() / 2, 2)
        assert bar.childAt(grip.toPoint()) is None, "a press there is the bar's own"

        QApplication.sendEvent(bar, _press(bar, grip.x(), grip.y()))
        QApplication.sendEvent(bar, _move(bar, grip.x(), grip.y() - 200))
        QApplication.sendEvent(bar, _release(bar, grip.x(), grip.y() - 200))

        assert bar.pos() == before
        assert not bar.is_dragging
        assert bar.cursor().shape() != Qt.CursorShape.OpenHandCursor

    def test_drawing_flips_the_status_to_edited(self):
        window = ReviewWindow(make_image())
        window._set_annotating(True)

        window._store.add(
            shapes.Pen(colour=QColor("#fff"), stroke_width=4, points=[QPointF(1, 1)])
        )

        assert "Edited" in window.footer_bar.status.text()

    def test_undo_and_redo_run_through_the_shared_store(self):
        window = ReviewWindow(make_image())
        window._store.add(
            shapes.Pen(colour=QColor("#fff"), stroke_width=4, points=[QPointF(1, 1)])
        )

        window._bar.undoRequested.emit()
        assert len(window._store) == 0

        window._bar.redoRequested.emit()
        assert len(window._store) == 1


class TestImageCoordinates:
    """Marks live in image space here, not screen space, because the image
    is the document -- so they survive a zoom and export where they looked.
    """

    def _canvas(self, image=None):
        from snipux.marks import MarkStore

        canvas = ImageCanvas(image or make_image(800, 600), MarkStore())
        canvas.resize(1020, 600)
        return canvas

    def test_the_centre_of_the_widget_is_the_centre_of_the_image(self):
        canvas = self._canvas()
        rect = canvas.document_rect()

        centre = canvas.to_image(rect.center())

        assert centre.x() == pytest.approx(400, abs=1)
        assert centre.y() == pytest.approx(300, abs=1)

    def test_the_same_pointer_position_maps_differently_at_a_different_zoom(self):
        # If it did not, ink drawn at 140% would land somewhere else on the
        # exported image.
        canvas = self._canvas()
        before = canvas.to_image(QPointF(500, 300))

        canvas.set_zoom(140)
        after = canvas.to_image(QPointF(500, 300))

        assert before != after

    def test_the_image_centre_stays_the_image_centre_at_any_zoom(self):
        canvas = self._canvas()

        for zoom in (60, 100, 160):
            canvas.set_zoom(zoom)
            centre = canvas.to_image(canvas.document_rect().center())
            assert centre.x() == pytest.approx(400, abs=1)

    def test_zoom_is_clamped_to_the_range_the_design_offers(self):
        canvas = self._canvas()
        low, high, _step = tokens.WinMetric.ZOOM_STEPS

        canvas.set_zoom(5)
        assert canvas.zoom == low

        canvas.set_zoom(500)
        assert canvas.zoom == high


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
        from PyQt6.QtGui import QImageReader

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
        assert "Edited" in window.footer_bar.status.text()

        window.save_as(tmp_path / "shot.png")

        assert "Saved" in window.footer_bar.status.text()
        assert window.footer_bar.folder_button.isEnabled()

    def test_copy_clears_the_dirty_state(self):
        window = ReviewWindow(make_image(64, 64))
        window._store.add(
            shapes.Pen(colour=QColor("#fff"), stroke_width=4, points=[QPointF(1, 1)])
        )

        window.copy()

        assert "Edited" not in window.footer_bar.status.text()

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
        assert "Saved" in window.footer_bar.status.text()

    def test_with_nothing_saved_yet_falls_through_to_save_as(self):
        window = ReviewWindow(make_image())
        calls = []
        window.save_as = lambda *a, **k: calls.append(True) or Path("/chosen.png")

        result = window.save()

        assert calls == [True]
        assert result == Path("/chosen.png")

    def test_on_a_format_qt_cannot_write_opens_save_as(self, tmp_path):
        # Per QImageWriter.supportedImageFormats(): this PyQt6 reads GIF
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

    def test_save_as_suggests_the_original_path_for_a_png(self, tmp_path):
        target = tmp_path / "shot.png"
        window = ReviewWindow(make_image(), saved_path=target)

        assert saving.suggested_path(window.document_path) == target


class _FakeDropEvent:
    """Stands in for a `QDropEvent`/`QDragEnterEvent`: `dragEnterEvent`/
    `dropEvent` only ever call `.mimeData()` and `.acceptProposedAction()`
    on it, and PyQt6's own event constructors are fiddlier to build by hand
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
            window._annotate_button,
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


class TestEveryToolSurvivesAPaint:
    """The crash: Blur and Pixelate are `ObscuringShape`s, which sample
    already-rendered pixels through `apply()` and raise from `draw()`. The
    canvas called `draw()` on every mark, so reaching for the blur tool
    took the window down.
    """

    def _drawn(self, tool: str) -> ReviewWindow:
        from snipux.marks import MarkStore

        window = ReviewWindow(make_image(600, 400))
        window.resize(1020, 700)
        window._set_annotating(True)
        window._canvas.resize(1020, 600)
        window._canvas.set_tool(tool)
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))
        return window

    @pytest.mark.parametrize("tool", ["pen", "highlighter", "arrow", "rect", "step", "blur"])
    def test_drawing_then_painting_does_not_raise(self, tool):
        window = self._drawn(tool)

        window._canvas.grab()  # a full paintEvent over the committed mark

        assert len(window._store) == 1

    def test_an_obscuring_mark_is_baked_rather_than_drawn(self):
        # Painting it would raise; it has to go through the composite.
        window = self._drawn("blur")

        composite = window._canvas.ink.composited()

        assert composite is not window._canvas._image

    def test_the_composite_is_cached_between_paints(self):
        # Re-sampling every obscuring mark on every frame would stall.
        window = self._drawn("blur")
        first = window._canvas.ink.composited()

        assert window._canvas.ink.composited() is first

    def test_the_composite_is_recomputed_when_marks_change(self):
        window = self._drawn("blur")
        first = window._canvas.ink.composited()

        window._store.undo()

        assert window._canvas.ink.composited() is not first


class TestTheStylePopoverIsReachable:
    """The other half of the report: the tools were selectable but not
    configurable -- no pen size, no brush size, no colour -- because what
    set those lived on the overlay window, and the review window had none.
    It gets the overlay's own style popover (#68), from the same style dot,
    over the same per-tool style.
    """

    def _editing(self) -> ReviewWindow:
        window = ReviewWindow(make_image(600, 400))
        window.resize(1020, 700)
        window._set_annotating(True)
        window._canvas.resize(1020, 600)
        return window

    @staticmethod
    def _drag(window: ReviewWindow, tool: str):
        window._bar.select_tool(tool)
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))
        return window._store.marks[-1]

    def _opened(self, tool: str) -> ReviewWindow:
        window = self._editing()
        window._bar.select_tool(tool)
        QTest.mouseClick(window._bar._style_dot, Qt.MouseButton.LeftButton)
        return window

    def test_it_stays_down_until_the_style_dot_opens_it(self):
        window = self._editing()

        window._bar.select_tool("pen")

        assert not window.styling.popover.isVisibleTo(window._canvas)

    def test_the_style_dot_opens_it_for_the_active_tool(self):
        window = self._opened("pen")

        assert window.styling.popover.isVisibleTo(window._canvas)
        assert window.styling.popover.sections() == ["color", "size"]
        assert window._bar._style_dot.is_open

    def test_for_a_redaction_it_offers_the_strength_alone(self):
        window = self._opened("blur")

        assert window.styling.popover.sections() == ["strength"]

    def test_the_eraser_does_not_open_it(self):
        window = self._opened("eraser")

        assert not window.styling.popover.isVisibleTo(window._canvas)

    def test_it_opens_above_the_bar(self):
        window = ReviewWindow(make_image(900, 600))
        window.resize(1020, 700)
        window.show()
        window._set_annotating(True)
        window._bar.select_tool("rect")

        window._toggle_style()

        assert window.styling.popover.isVisible()
        assert window.styling.popover.geometry().bottom() < window._bar.geometry().top()

    def test_it_stays_open_across_picks_and_keys(self):
        window = self._opened("rect")
        popover = window.styling.popover

        QTest.mouseClick(popover._swatch_buttons[tokens.INK_SWATCHES[2][1]], Qt.MouseButton.LeftButton)
        QTest.mouseClick(popover._fill_button, Qt.MouseButton.LeftButton)
        QTest.keyClick(window, Qt.Key.Key_D)

        assert popover.isVisibleTo(window._canvas)

    def test_the_stroke_slider_sets_the_next_marks_stroke(self):
        window = self._opened("pen")

        window.styling.popover._size_slider.setValue(22)

        assert self._drag(window, "pen").stroke_width == 22

    def test_a_swatch_sets_the_next_marks_colour(self):
        window = self._opened("rect")
        _name, hex_colour = tokens.INK_SWATCHES[5]

        QTest.mouseClick(window.styling.popover._swatch_buttons[hex_colour], Qt.MouseButton.LeftButton)

        assert self._drag(window, "rect").colour == QColor(hex_colour)

    def test_a_fill_and_line_pick_reach_the_next_mark(self):
        window = self._opened("ellipse")

        QTest.mouseClick(window.styling.popover._fill_button, Qt.MouseButton.LeftButton)
        QTest.mouseClick(window.styling.popover._dash_button, Qt.MouseButton.LeftButton)

        mark = self._drag(window, "ellipse")
        assert (mark.fill, mark.dash) == ("filled", "dashed")

    def test_a_strength_reaches_the_next_redaction(self):
        window = self._opened("pixelate")

        window.styling.popover._strength_slider.setValue(14)

        assert self._drag(window, "pixelate").strength == 14

    def test_the_style_dot_previews_what_it_set(self):
        window = self._opened("pen")
        _name, red = tokens.INK_SWATCHES[1]

        QTest.mouseClick(window.styling.popover._swatch_buttons[red], Qt.MouseButton.LeftButton)
        window.styling.popover._size_slider.setValue(11)

        assert (window._bar._style_dot.style.colour, window._bar._style_dot.style.size) == (red, 11)

    def test_the_style_keys_work_while_editing(self):
        window = self._editing()
        window._bar.select_tool("arrow")
        seed = window.styling.styles.of("arrow")

        QTest.keyClick(window, Qt.Key.Key_2)
        QTest.keyClick(window, Qt.Key.Key_BracketRight)
        QTest.keyClick(window, Qt.Key.Key_D)

        style = window.styling.styles.of("arrow")
        assert (style.colour, style.size, style.dash) == (
            tokens.INK_SWATCHES[1][1], seed.size + 1, "dashed"
        )

    def test_the_style_keys_do_nothing_while_not_editing(self):
        window = ReviewWindow(make_image())
        window._bar.select_tool("pen")
        before = window.styling.styles.of("pen")

        QTest.keyClick(window, Qt.Key.Key_2)

        assert window.styling.styles.of("pen") == before

    def test_it_draws_with_the_style_the_overlay_left_for_the_session(self):
        session_styles.update("pen", colour="#123456", size=9)
        window = self._editing()

        mark = self._drag(window, "pen")

        assert (mark.colour, mark.stroke_width) == (QColor("#123456"), 9)

    def test_leaving_edit_mode_puts_it_away(self):
        window = self._opened("pen")

        window._set_annotating(False)

        assert not window.styling.popover.isVisibleTo(window._canvas)
        assert not window._bar._style_dot.is_open


class TestEditLabel:
    def test_the_button_says_edit_not_annotate(self):
        assert ReviewWindow(make_image())._annotate_button.text() == "Edit"

    def test_and_done_editing_while_editing(self):
        window = ReviewWindow(make_image())

        window._set_annotating(True)

        assert window._annotate_button.text() == "Done editing"


class TestTextTool:
    """The text tool works here now: it drives the same `TextLabelEditor`
    the overlay does, with one difference -- the field is placed at the
    widget point clicked, but the mark it commits is stored in image
    coordinates like every other mark in this window.
    """

    def _editing(self) -> ReviewWindow:
        window = ReviewWindow(make_image(600, 400))
        window.resize(1020, 700)
        window._canvas.resize(1020, 600)
        window._set_annotating(True)
        window._canvas.set_tool("text")
        return window

    def test_clicking_opens_a_label_and_commits_no_mark_yet(self):
        window = self._editing()

        window._canvas.mousePressEvent(_press(window._canvas, 500, 300))

        assert window._canvas.labels.editor.field is not None
        assert len(window._store) == 0

    def test_typing_then_finishing_commits_a_text_mark(self):
        window = self._editing()
        window._canvas.mousePressEvent(_press(window._canvas, 500, 300))

        window._canvas.labels.editor.field.setText("hello")
        window._canvas.labels.editor.commit()

        assert len(window._store) == 1
        assert window._store.marks[0].text == "hello"

    def test_a_second_label_does_not_repeat_the_first(self):
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 500, 300))
        canvas.labels.editor.field.setText("one")
        canvas.labels.editor.commit()

        canvas.mousePressEvent(_press(canvas, 520, 340))

        assert [mark.text for mark in window._store.marks] == ["one"]
        assert canvas.labels.editor.field.text() == ""

    def test_a_label_still_being_typed_is_in_the_picture(self):
        # The bar's Copy takes no focus, so nothing ended the edit and the
        # image was copied without the label.
        window = self._editing()
        canvas = window._canvas
        bare = canvas.rendered_image()
        canvas.mousePressEvent(_press(canvas, 500, 300))
        canvas.labels.editor.field.setText("hello")

        image = canvas.rendered_image()

        assert [mark.text for mark in window._store.marks] == ["hello"]
        assert image != bare

    def test_the_mark_is_stored_in_image_coordinates(self):
        # The widget point clicked is not the image point stored -- if it
        # were, the label would export somewhere else entirely.
        window = self._editing()
        canvas = window._canvas

        canvas.mousePressEvent(_press(canvas, 500, 300))
        canvas.labels.editor.field.setText("x")
        canvas.labels.editor.commit()

        expected = canvas.to_image(QPointF(500, 300))
        assert window._store.marks[0].point == expected

    def test_an_empty_label_commits_nothing(self):
        window = self._editing()
        window._canvas.mousePressEvent(_press(window._canvas, 500, 300))

        window._canvas.labels.editor.commit()

        assert len(window._store) == 0

    def test_a_second_click_commits_the_first_label(self):
        # A click elsewhere never blurs the field, so nothing else would
        # force the commit and the first label would be lost.
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 250))
        canvas.labels.editor.field.setText("first")

        canvas.mousePressEvent(_press(canvas, 600, 350))

        assert len(window._store) == 1
        assert window._store.marks[0].text == "first"

    def test_switching_to_another_tool_commits_it_too(self):
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 250))
        canvas.labels.editor.field.setText("kept")

        canvas.set_tool("pen")
        canvas.mousePressEvent(_press(canvas, 500, 300))

        assert any(getattr(m, "text", None) == "kept" for m in window._store.marks)

    def test_leaving_edit_mode_commits_it(self):
        window = self._editing()
        window._canvas.mousePressEvent(_press(window._canvas, 400, 250))
        window._canvas.labels.editor.field.setText("saved on exit")

        window._set_annotating(False)

        assert len(window._store) == 1

    def test_abandon_drops_it_without_committing(self):
        window = self._editing()
        window._canvas.mousePressEvent(_press(window._canvas, 400, 250))
        window._canvas.labels.editor.field.setText("discarded")

        window._canvas.labels.abandon()

        assert len(window._store) == 0

    def test_the_text_mark_reaches_the_exported_image(self, tmp_path):
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 500, 300))
        canvas.labels.editor.field.setText("exported")
        canvas.labels.editor.commit()

        target = window.save_as(tmp_path / "with-text.png")

        assert target.exists()
        assert any(getattr(m, "text", None) == "exported" for m in window._store.marks)


class TestCalloutInReviewWindow:
    """Callout's own click-then-type flow (see `shapes.Callout` and
    `ImageCanvas._start_callout_text_entry`), mirrored here from the
    overlay's identical behaviour -- the same `FloatingBar`/`MarkStore`
    this window shares with it, per the module docstring's "not a second
    editor."
    """

    def _editing(self) -> ReviewWindow:
        window = ReviewWindow(make_image(600, 400))
        window.resize(1020, 700)
        window._canvas.resize(1020, 600)
        window._set_annotating(True)
        window._canvas.set_tool("callout")
        return window

    def test_the_drag_alone_commits_nothing_and_opens_the_editor(self):
        window = self._editing()
        canvas = window._canvas

        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))

        assert len(window._store) == 0
        assert canvas.labels.editor.field is not None
        assert not canvas.labels.editor.field.isHidden()

    def test_typing_then_finishing_commits_one_callout_mark(self):
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))

        canvas.labels.editor.field.setText("hello")
        canvas.labels.editor.commit()

        assert len(window._store) == 1
        mark = window._store.marks[0]
        assert isinstance(mark, shapes.Callout)
        assert mark.text == "hello"

    def test_committing_with_nothing_typed_still_keeps_the_body_and_tail(self):
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))

        canvas.labels.editor.commit()

        assert len(window._store) == 1
        assert window._store.marks[0].text == ""

    def test_one_undo_removes_the_whole_mark(self):
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))
        canvas.labels.editor.field.setText("hello")
        canvas.labels.editor.commit()
        assert len(window._store) == 1

        window._store.undo()

        assert len(window._store) == 0

    def test_drawing_then_painting_does_not_raise(self):
        # Same crash class TestEveryToolSurvivesAPaint guards against, for
        # both the pending (no mark yet) and the committed callout.
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))

        canvas.grab()  # while the field is open and nothing is committed yet

        canvas.labels.editor.field.setText("hi")
        canvas.labels.editor.commit()
        canvas.grab()  # and again once it is a real mark

        assert len(window._store) == 1

    def test_its_body_is_painted_while_its_text_is_typed(self):
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))
        canvas.labels.editor.field.hide()  # it lies over the body

        pending = canvas.grab().toImage()
        canvas.labels.pending_callout = None

        assert canvas.grab().toImage() != pending

    def test_escape_with_nothing_typed_keeps_it(self):
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))

        canvas.labels.abandon()

        assert [type(mark) for mark in window._store.marks] == [shapes.Callout]
        assert canvas.labels.pending_callout is None


class TestThePopoverFollowsTheTool:
    def test_it_styles_whichever_tool_is_armed(self):
        # Left untold it would style whichever tool it last showed.
        window = ReviewWindow(make_image())
        window.resize(1020, 700)
        window._set_annotating(True)
        window._bar.select_tool("pen")
        window._toggle_style()

        QTest.keyClick(window, Qt.Key.Key_T)

        assert window.styling.popover.tool == "text"
        assert window.styling.popover.isVisibleTo(window._canvas)
        assert window.styling.popover._size_slider.toolTip() == "Text size — [ ]"


class TestEveryToolIsNamedOnScreen:
    """The eraser had no on-screen name anywhere: the old settings tray
    named every other tool, but only appeared for tools with colour and
    stroke to set. Its glyph is not self-explanatory at 16px, so the one tool
    with nothing to configure was the one tool you could not identify.
    """

    def _editing(self) -> ReviewWindow:
        window = ReviewWindow(make_image())
        window.resize(1020, 700)
        window._set_annotating(True)
        return window

    def test_the_eraser_is_named(self):
        window = self._editing()

        window._bar.select_tool("eraser")
        window.hint.sync()

        assert window.hint.strip.isVisibleTo(window._canvas)
        assert window.hint.strip._pill._text_label.text() == "Eraser"

    def test_the_eraser_says_what_it_does(self):
        window = self._editing()

        window._bar.select_tool("eraser")
        window.hint.sync()

        assert window.hint.strip._hint.text() == tokens.TOOL_HINTS["eraser"]

    def test_a_draw_tool_is_named_too_until_the_style_popover_opens(self):
        # The strip names every tool, and gives way to the popover rather
        # than landing on it.
        window = self._editing()
        window._bar.select_tool("pen")

        assert window.hint.strip.isVisibleTo(window._canvas)
        assert window.hint.strip._pill._text_label.text() == "Pen"

        window._toggle_style()

        assert not window.hint.strip.isVisibleTo(window._canvas)
        assert window.styling.popover.isVisibleTo(window._canvas)

        window._toggle_style()

        assert window.hint.strip.isVisibleTo(window._canvas)

    def test_leaving_edit_mode_puts_the_strip_away(self):
        window = self._editing()
        window._bar.select_tool("eraser")
        window.hint.sync()

        window._set_annotating(False)

        assert not window.hint.strip.isVisibleTo(window._canvas)


class TestToolButtonsCarryTooltips:
    def test_every_tool_button_has_one(self):
        window = ReviewWindow(make_image())

        for tool, button in window._bar._tool_buttons.items():
            assert button.toolTip(), f"{tool} has no tooltip"

    def test_the_tooltip_names_the_tool_and_its_key(self):
        window = ReviewWindow(make_image())

        assert window._bar._tool_buttons["eraser"].toolTip() == "Eraser — E"

    def test_buttons_track_the_mouse_so_the_tooltip_timer_fires(self):
        # Qt's wake-up timer is driven by moves over the widget, not by the
        # enter event alone.
        window = ReviewWindow(make_image())

        assert window._bar._tool_buttons["eraser"].hasMouseTracking()


class TestEraserReachesEveryMark:
    """It looked like the eraser only worked on freehand strokes. Two
    causes: a mark's hit tolerance is fixed in image units, so at anything
    under 100% zoom it shrank on screen to a couple of pixels; and a box's
    empty middle deliberately hit nothing at all.
    """

    def _store_with(self, shape):
        from snipux.marks import MarkStore

        store = MarkStore()
        store.add(shape)
        return store

    def _two_point(self, tool):
        from snipux.marks import begin_stroke, extend_stroke

        shape = begin_stroke(
            tool, QPointF(100, 100), colour=QColor("#e3ff4f"), stroke_width=6
        )
        extend_stroke(shape, QPointF(300, 250))
        return shapes.finalize_mark(shape)

    @pytest.mark.parametrize("tool", ["pen", "highlighter", "arrow", "rect",
                                      "ellipse", "line", "blur"])
    def test_clicking_a_mark_erases_it(self, tool):
        shape = self._two_point(tool)
        store = self._store_with(shape)
        centre = QPointF(200, 175)

        assert store.erase(centre) is not None, f"{tool} could not be erased"

    def test_a_box_is_erased_by_clicking_inside_it(self):
        # The empty middle used to hit nothing, which is most of why the
        # eraser read as broken.
        store = self._store_with(self._two_point("rect"))

        assert store.erase(QPointF(200, 175)) is not None

    def test_but_a_mark_inside_the_box_still_wins(self):
        # Outlines are tested first, all of them, so clicking near the mark
        # inside a box takes the mark rather than the box.
        from snipux.marks import MarkStore

        store = MarkStore()
        store.add(self._two_point("rect"))
        inner = shapes.StepMarker(
            colour=QColor("#fff"), stroke_width=6, point=QPointF(200, 175), number=1
        )
        store.add(inner)

        assert store.erase(QPointF(200, 175)) is inner

    def test_slack_forgives_a_near_miss_on_a_thin_outline(self):
        # What the review window passes, scaled against the live zoom.
        store = self._store_with(self._two_point("line"))
        near_miss = QPointF(200, 175 + 9)

        assert store.erase(near_miss, slack=0.0) is None
        store.undo() if store.can_undo else None
        store = self._store_with(self._two_point("line"))
        assert store.erase(near_miss, slack=12.0) is not None


class TestFamilySlots:
    """The review window's bar is the overlay's, families and all. Picking a
    tool uses it: a click arms the sibling the slot shows, a click on the
    armed slot opens or closes its menu, and neither ever cycles.
    """

    def _editing(self) -> ReviewWindow:
        window = ReviewWindow(make_image())
        window.resize(1020, 700)
        window._set_annotating(True)
        return window

    def test_the_first_click_arms_the_current_shape(self):
        window = self._editing()

        QTest.mouseClick(window._bar._tool_buttons["shapes"], Qt.MouseButton.LeftButton)

        assert window._bar.active_tool == "rect"

    def test_clicking_the_armed_slot_opens_its_menu_and_keeps_the_shape(self):
        window = self._editing()
        button = window._bar._tool_buttons["shapes"]

        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)

        assert window.bar_menus.families["shapes"].isVisibleTo(window._canvas)
        assert window._bar.active_tool == "rect"

    def test_clicking_it_once_more_closes_the_menu(self):
        window = self._editing()
        button = window._bar._tool_buttons["shapes"]

        for _ in range(3):
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)

        assert not window.bar_menus.families["shapes"].isVisibleTo(window._canvas)
        assert window._bar.active_tool == "rect"

    def test_the_notch_opens_the_family_menu(self):
        window = self._editing()
        notch = window._bar._tool_buttons["redact"].notch

        QTest.mouseClick(notch, Qt.MouseButton.LeftButton)

        assert window._bar.active_tool == "blur", "the first click arms, wherever it lands"
        assert not window.bar_menus.families["redact"].isVisibleTo(window._canvas)

        QTest.mouseClick(notch, Qt.MouseButton.LeftButton)

        assert window.bar_menus.families["redact"].isVisibleTo(window._canvas)

    def test_a_row_arms_its_sibling_and_the_slot_shows_it(self):
        window = self._editing()
        window._bar.select_tool("rect")
        QTest.mouseClick(window._bar._tool_buttons["shapes"].notch, Qt.MouseButton.LeftButton)
        menu = window.bar_menus.families["shapes"]

        QTest.mouseClick(menu._rows["ellipse"], Qt.MouseButton.LeftButton)

        assert window._bar.active_tool == "ellipse"
        assert window._canvas._tool == "ellipse"
        assert window._bar._tool_buttons["shapes"]._icon_name == "ellipse"
        assert not menu.isVisibleTo(window._canvas)

    def test_choosing_from_the_menu_also_moves_the_glyph(self):
        window = ReviewWindow(make_image())

        window._bar.select_tool("line")

        assert window._bar._tool_buttons["shapes"]._icon_name == "line"

    def test_a_press_on_the_image_closes_the_menu_and_draws(self):
        window = self._editing()
        window._bar.select_tool("rect")
        QTest.mouseClick(window._bar._tool_buttons["shapes"].notch, Qt.MouseButton.LeftButton)
        canvas = window._canvas
        canvas.resize(1020, 600)

        QApplication.sendEvent(canvas, _press(canvas, 400, 300))

        assert not window.bar_menus.families["shapes"].isVisibleTo(canvas)
        assert canvas.drawing.stroke is not None

    @pytest.mark.parametrize(
        "key,tool",
        [
            (Qt.Key.Key_R, "rect"),
            (Qt.Key.Key_O, "ellipse"),
            (Qt.Key.Key_L, "line"),
            (Qt.Key.Key_A, "arrow"),
            (Qt.Key.Key_E, "eraser"),
        ],
    )
    def test_each_key_reaches_its_tool_while_editing(self, key, tool):
        window = self._editing()

        QTest.keyClick(window, key)

        assert window._bar.active_tool == tool

    def test_b_cycles_the_redaction_family(self):
        window = self._editing()

        seen = []
        for _ in range(5):
            QTest.keyClick(window, Qt.Key.Key_B)
            seen.append(window._bar.active_tool)

        assert seen == ["blur", "pixelate", "blackout", "spotlight", "blur"]

    def test_the_keys_do_nothing_while_not_editing(self):
        window = ReviewWindow(make_image())

        QTest.keyClick(window, Qt.Key.Key_R)

        assert window._bar.active_tool is None


class TestHoverNamesTheTool:
    def test_hovering_names_the_tool_without_arming_it(self):
        window = ReviewWindow(make_image())
        window.resize(1020, 700)
        window._set_annotating(True)
        window._bar.select_tool("pen")
        window.hint.sync()

        window._bar._tool_buttons["eraser"].hovered.emit("eraser")

        assert window.hint.strip._pill._text_label.text() == "Eraser"
        assert window._bar.active_tool == "pen", "hovering must not arm anything"

    def test_hovering_leaves_an_open_style_popover_alone(self):
        # The strip would land on the popover, which is what is being used.
        window = ReviewWindow(make_image())
        window.resize(1020, 700)
        window._set_annotating(True)
        window._bar.select_tool("pen")
        window._toggle_style()

        window._bar._tool_buttons["eraser"].hovered.emit("eraser")
        on_hover = window.hint.strip.isVisibleTo(window._canvas)
        window._bar._tool_buttons["eraser"].unhovered.emit()

        assert not on_hover
        assert window.styling.popover.isVisibleTo(window._canvas)


class TestCopyConfirms:
    def test_copy_shows_a_toast(self):
        # A word changing in the footer is not where anyone is looking when
        # they press the button they just pressed.
        window = ReviewWindow(make_image(64, 64))
        window.resize(1020, 700)

        window.copy()

        assert window._toast._text_label.text() == "Copied to clipboard"

    def test_save_as_shows_one_too(self, tmp_path):
        window = ReviewWindow(make_image(64, 64))
        window.resize(1020, 700)

        window.save_as(tmp_path / "shot.png")

        assert "Saved to" in window._toast._text_label.text()


class TestLabelsAreClickableAndNotBlackBoxes:
    """Two faults in one feature. `Text.draw` puts the chip's top-left at
    the anchor while `hit_test` centred a fixed box *on* it, so the label
    you could see was not the label you could click; and the live field had
    no stylesheet at all, so a QLineEdit painted its palette's opaque base
    -- a black rectangle over the screenshot.
    """

    def _label(self, text="asdasdas"):
        return shapes.Text(
            colour=QColor("#e3ff4f"), stroke_width=6,
            point=QPointF(100, 100), text=text,
        )

    def _store_with(self, shape):
        from snipux.marks import MarkStore

        store = MarkStore()
        store.add(shape)
        return store

    def test_the_hit_region_is_the_chip_that_is_drawn(self):
        label = self._label()

        assert label.hit_test(label.chip_rect().center())

    def test_clicking_the_far_end_of_a_label_erases_it(self):
        # The end furthest from the anchor is exactly what the old centred
        # box missed.
        label = self._label("a much longer label than before")
        store = self._store_with(label)
        far_end = QPointF(label.chip_rect().right() - 4, label.chip_rect().center().y())

        assert store.erase(far_end) is label

    def test_a_longer_label_has_a_wider_hit_region(self):
        assert (
            self._label("a much longer label").chip_rect().width()
            > self._label("x").chip_rect().width()
        )

    def test_the_live_field_is_styled_so_it_is_not_an_opaque_box(self):
        window = ReviewWindow(make_image())
        window.resize(1020, 700)
        window._set_annotating(True)

        window._canvas.labels.editor.begin(QPointF(200, 200), QColor("#e3ff4f"), 6)

        style = window._canvas.labels.editor.field.styleSheet()
        assert "background: rgba(" in style, "an unstyled QLineEdit paints an opaque box"
        assert "border-radius" in style


class TestEraserSweeps:
    """Rubbing something out is a sweep everywhere else it exists; making
    the user aim at each mark in turn was the odd one out.
    """

    def _editing(self):
        window = ReviewWindow(make_image(600, 400))
        window.resize(1020, 700)
        window._canvas.resize(1020, 600)
        window._set_annotating(True)
        window._canvas.set_tool("eraser")
        return window

    def _pen_at(self, x, y):
        # Two points, not one: a single-point polyline has no path, so it
        # would hit-test as nothing and the test would pass for the wrong
        # reason.
        return shapes.Pen(
            colour=QColor("#fff"), stroke_width=8,
            points=[QPointF(x - 6, y), QPointF(x + 6, y)],
        )

    def test_a_drag_erases_everything_it_passes_over(self):
        window = self._editing()
        canvas = window._canvas
        for x in (100, 150, 200):
            window._store.add(self._pen_at(x, 200))
        assert len(window._store) == 3

        start = canvas.document_rect().topLeft()
        scale = canvas.scale()
        canvas.mousePressEvent(
            _press(canvas, start.x() + 100 * scale, start.y() + 200 * scale)
        )
        for x in (120, 150, 180, 200):
            canvas.mouseMoveEvent(
                _move(canvas, start.x() + x * scale, start.y() + 200 * scale)
            )
        canvas.mouseReleaseEvent(
            _release(canvas, start.x() + 200 * scale, start.y() + 200 * scale)
        )

        assert len(window._store) == 0, "a sweep should take all three"

    def test_the_sweep_stops_at_release(self):
        window = self._editing()
        canvas = window._canvas
        window._store.add(self._pen_at(100, 200))
        start = canvas.document_rect().topLeft()
        scale = canvas.scale()
        canvas.mousePressEvent(_press(canvas, start.x() + 400 * scale, start.y() + 50 * scale))
        canvas.mouseReleaseEvent(_release(canvas, start.x() + 400 * scale, start.y() + 50 * scale))

        # Moving after release must not keep erasing.
        canvas.mouseMoveEvent(_move(canvas, start.x() + 100 * scale, start.y() + 200 * scale))

        assert len(window._store) == 1


class TestToastClearsTheBar:
    """Both wanted bottom centre, so the toast landed underneath the
    floating bar and showed as a dark sliver poking out from it -- which
    reads as a rendering fault rather than a message.
    """

    def _window(self):
        window = ReviewWindow(make_image(900, 600))
        window.resize(1020, 700)
        window.show()
        return window

    def test_with_no_bar_it_uses_the_canvas_floor(self):
        window = self._window()

        window.copy()

        assert window._toast.geometry().bottom() > window._canvas.height() - 80

    def test_while_editing_it_sits_clear_of_the_bar(self):
        window = self._window()
        window._set_annotating(True)

        window.copy()

        assert not window._toast.geometry().intersects(window._bar.geometry())

    def test_it_also_clears_an_open_style_popover(self):
        window = self._window()
        window._set_annotating(True)
        window._bar.select_tool("pen")
        window._toggle_style()
        popover = window.styling.popover.geometry()
        assert window.styling.popover.isVisible()

        window.copy()

        assert not window._toast.geometry().intersects(popover)
        assert window._toast.geometry().bottom() <= popover.top()


def _hover(widget, x, y):
    """A move with no button held -- what arrives after a release was lost."""
    return QMouseEvent(
        QEvent.Type.MouseMove, QPointF(x, y), QPointF(x, y),
        Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )


class TestADragEndsWithoutItsRelease:
    """The review canvas keeps the overlay's guards: a release that never
    arrives must not leave a mark stretching after the pointer.
    """

    def _dragging(self, tool: str = "rect") -> ReviewWindow:
        window = ReviewWindow(make_image(600, 400))
        window.resize(1020, 700)
        window._set_annotating(True)
        window._canvas.resize(1020, 600)
        window._bar.select_tool(tool)
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        return window

    def test_a_move_with_no_button_held_commits_the_mark(self):
        window = self._dragging()
        canvas = window._canvas

        canvas.mouseMoveEvent(_hover(canvas, 700, 500))

        assert canvas.drawing.stroke is None
        assert len(window._store) == 1
        # As the drag stood at its last move, not where the pointer went on to.
        assert window._store.marks[0].end == canvas.to_image(QPointF(500, 380))

    def test_later_movement_no_longer_stretches_it(self):
        window = self._dragging()
        canvas = window._canvas
        canvas.mouseMoveEvent(_hover(canvas, 700, 500))

        canvas.mouseMoveEvent(_move(canvas, 900, 580))

        assert window._store.marks[0].end == canvas.to_image(QPointF(500, 380))

    def test_a_new_press_commits_the_open_drag_first(self):
        window = self._dragging()
        canvas = window._canvas

        canvas.mousePressEvent(_press(canvas, 200, 150))

        assert len(window._store) == 1
        assert window._store.marks[0].end == canvas.to_image(QPointF(500, 380))

    def test_focus_leaving_the_window_commits_it(self):
        window = self._dragging()
        canvas = window._canvas

        QApplication.sendEvent(canvas, QEvent(QEvent.Type.WindowDeactivate))

        assert canvas.drawing.stroke is None
        assert len(window._store) == 1


class TestBlackoutExportsItsFill:
    def test_the_blacked_out_pixels_are_the_blackout_fill(self):
        window = ReviewWindow(make_image(600, 400))
        window.resize(1020, 700)
        window._set_annotating(True)
        canvas = window._canvas
        canvas.resize(1020, 600)
        window._bar.select_tool("blackout")

        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))
        inside = canvas.to_image(QPointF(450, 340)).toPoint()

        rendered = window._canvas.rendered_image()

        assert type(window._store.marks[0]) is shapes.Blackout
        assert rendered.pixelColor(inside) == QColor(tokens.BLACKOUT_FILL)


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
        from snipux import overlay, setup_desktop

        setup_desktop.save_watermark_text("acme")
        overlay.watermark_session.enabled = True
        window = ReviewWindow(make_image())

        assert window._canvas.rendered_image() == make_image()


class TestTheHighlighterSnapsToTextHere:
    """The review window snaps a highlighter sweep the way the overlay does,
    against the snip itself -- its marks are already in the image's pixels."""

    @staticmethod
    def _text_image() -> QImage:
        image = QImage(600, 400, QImage.Format.Format_RGB32)
        image.fill(QColor("#ffffff"))
        painter = QPainter(image)
        font = QFont()
        font.setPixelSize(18)
        painter.setFont(font)
        painter.setPen(QColor("#202020"))
        painter.drawText(QPointF(40, 200), "several words of text")
        painter.end()
        return image

    def test_a_sweep_over_text_commits_as_a_band_on_the_line(self):
        window = ReviewWindow(self._text_image())
        window.resize(1020, 700)
        window._set_annotating(True)
        canvas = window._canvas
        canvas.resize(1020, 600)
        window._bar.select_tool("highlighter")
        rect = canvas.document_rect()
        scale = rect.width() / 600

        def on_screen(x, y):
            return rect.x() + x * scale, rect.y() + y * scale

        canvas.mousePressEvent(_press(canvas, *on_screen(60, 197)))
        canvas.mouseMoveEvent(_move(canvas, *on_screen(110, 190)))
        canvas.mouseMoveEvent(_move(canvas, *on_screen(160, 196)))
        canvas.mouseReleaseEvent(_release(canvas, *on_screen(160, 196)))

        (mark,) = window._store.marks
        (band,) = mark.bands
        # Image pixels: the line of text sits at roughly y=186 to y=205.
        assert 178 <= band.top() <= 190 and 200 <= band.bottom() <= 212
        assert band.left() <= 42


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


class TestUndoWorksInTheEditor:
    """The bar's Undo and Redo were built disabled and nothing in this
    window ever enabled them, and Ctrl+Z was not handled at all -- though
    both tooltips name it."""

    @staticmethod
    def _pen():
        return shapes.Pen(colour=QColor("#fff"), stroke_width=4, points=[QPointF(1, 1)])

    def test_the_buttons_follow_what_can_be_undone(self):
        window = ReviewWindow(make_image(100, 100))
        assert not window._bar._undo_button.isEnabled()

        window._store.add(self._pen())

        assert window._bar._undo_button.isEnabled()
        assert not window._bar._redo_button.isEnabled()

        window._bar.undoRequested.emit()

        assert len(window._store) == 0
        assert not window._bar._undo_button.isEnabled()
        assert window._bar._redo_button.isEnabled()

    def test_ctrl_z_and_ctrl_shift_z(self):
        window = ReviewWindow(make_image(100, 100))
        window._store.add(self._pen())

        QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)

        assert len(window._store) == 0

        QTest.keyClick(
            window,
            Qt.Key.Key_Z,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
        )

        assert len(window._store) == 1

    def test_the_buttons_follow_a_newly_opened_image(self, tmp_path):
        window = ReviewWindow(make_image(100, 100))
        target = tmp_path / "other.png"
        make_image(10, 10).save(str(target), "PNG")
        window.open_path(target)

        window._store.add(self._pen())

        assert window._bar._undo_button.isEnabled()


class TestClosingAsksBeforeDroppingInk:
    def _edited(self):
        window = ReviewWindow(make_image(100, 100))
        window._store.add(
            shapes.Pen(colour=QColor("#fff"), stroke_width=4, points=[QPointF(1, 1)])
        )
        window.show()
        return window

    def test_cancel_keeps_the_window_and_its_ink(self, monkeypatch):
        window = self._edited()
        closed = []
        window.closed.connect(lambda: closed.append(True))
        monkeypatch.setattr(
            QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Cancel
        )

        window.close()

        assert window.isVisible()
        assert closed == []
        assert len(window._store) == 1

    def test_discard_closes(self, monkeypatch):
        window = self._edited()
        closed = []
        window.closed.connect(lambda: closed.append(True))
        monkeypatch.setattr(
            QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard
        )

        window.close()

        assert not window.isVisible()
        assert closed == [True]

    def test_nothing_is_asked_of_an_unedited_window(self, monkeypatch):
        window = ReviewWindow(make_image(100, 100))
        window.show()
        monkeypatch.setattr(
            QMessageBox, "question", lambda *a, **k: pytest.fail("asked")
        )

        window.close()

        assert not window.isVisible()


class TestTwoSpotlightsPreviewAsTheySave:
    def test_each_hole_stays_clear_on_screen(self):
        image = make_image(300, 300)
        image.fill(QColor("#ffffff"))
        window = ReviewWindow(image)
        for start, end in (((20, 20), (120, 120)), ((180, 180), (280, 280))):
            window._store.add(
                shapes.Spotlight(
                    colour=QColor("#fff"),
                    stroke_width=4,
                    start=QPointF(*start),
                    end=QPointF(*end),
                )
            )

        shown = window._canvas.ink.composited()
        saved = window._canvas.rendered_image()

        for point in ((70, 70), (230, 230), (150, 150)):
            assert shown.pixelColor(*point) == saved.pixelColor(*point)
        assert shown.pixelColor(70, 70) == QColor("#ffffff")


class TestABlurPreviewsAsItSaves:
    def test_it_covers_the_ink_under_it_and_not_the_ink_over_it(self):
        image = make_image(300, 200)
        image.fill(QColor("#ffffff"))
        store = MarkStore()
        for kind, start, end in (
            (shapes.Blackout, (20, 20), (60, 60)),
            (shapes.Blur, (10, 10), (120, 120)),
            (shapes.Rectangle, (30, 80), (100, 110)),
        ):
            store.add(
                kind(colour=QColor("#ff0000"), stroke_width=4,
                     start=QPointF(*start), end=QPointF(*end))
            )
        canvas = ImageCanvas(image, store)
        canvas.resize(396, 296)                 # shown pixel for pixel

        shown = canvas.grab().toImage().scaled(396, 296)
        saved = canvas.rendered_image()

        left, top = canvas.document_rect().topLeft().toPoint().x(), canvas.document_rect().top()
        for x, y in ((40, 40), (20, 60), (65, 110), (200, 150)):
            got, want = shown.pixelColor(left + x, round(top) + y), saved.pixelColor(x, y)
            assert all(
                abs(a - b) < 12 for a, b in zip(got.getRgb(), want.getRgb())
            ), (x, y)


class TestTheEyedropper:
    def _window(self):
        image = make_image(300, 200)
        image.fill(QColor("#336699"))
        window = ReviewWindow(image)
        window.resize(900, 600)
        window._set_annotating(True)
        window._canvas.resize(900, 500)
        window._bar.select_tool("eyedropper")
        return window

    def test_a_click_copies_the_colour_under_it_and_draws_nothing(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_text_to_clipboard", copied.append)
        window = self._window()
        centre = window._canvas.document_rect().center()

        window._canvas.mousePressEvent(_press(window._canvas, centre.x(), centre.y()))

        assert copied == ["#336699"]
        assert not window._store and not window.has_unsaved_work
        assert "#336699" in window._toast._text_label.text()

    def test_off_the_picture_there_is_no_colour(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_text_to_clipboard", copied.append)
        window = self._window()
        edge = window._canvas.document_rect().topLeft()

        window._canvas.mousePressEvent(_press(window._canvas, edge.x() - 1, edge.y() + 5))

        assert copied == []


class TestSelectingAMark:
    @pytest.fixture()
    def window(self):
        window = ReviewWindow(make_image())
        window.show()
        QTest.qWaitForWindowExposed(window)
        window._toggle_annotating()
        yield window
        window.hide()
        window.deleteLater()
        # Deleted now, while its Python half is whole.
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    @staticmethod
    def _box(window, kind=shapes.Rectangle, start=(100, 100), end=(300, 250), **more):
        mark = kind(
            colour=QColor("#ff0000"), stroke_width=4,
            start=QPointF(*start), end=QPointF(*end), **more,
        )
        window._store.add(mark)
        return mark

    @staticmethod
    def _at(window, x, y):
        return window._canvas.to_widget(QPointF(x, y))

    def _click(self, window, x, y):
        point = self._at(window, x, y)
        window._canvas.mousePressEvent(_press(window._canvas, point.x(), point.y()))
        window._canvas.mouseReleaseEvent(_release(window._canvas, point.x(), point.y()))

    def _drag(self, window, start, end):
        start, end = self._at(window, *start), self._at(window, *end)
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, start.x(), start.y()))
        canvas.mouseMoveEvent(_move(canvas, end.x(), end.y()))
        canvas.mouseReleaseEvent(_release(canvas, end.x(), end.y()))

    def test_select_is_what_the_tools_open_with(self, window):
        assert window._bar.active_tool == tokens.SELECT_TOOL

    def test_v_comes_back_to_it(self, window):
        QTest.keyClick(window, Qt.Key.Key_R)
        QTest.keyClick(window, Qt.Key.Key_V)

        assert window._bar.active_tool == tokens.SELECT_TOOL

    def test_the_overlays_bar_has_none(self):
        bar = FloatingBar()

        assert tokens.SELECT_TOOL not in bar._tool_buttons

    def test_a_click_takes_the_one_on_top_and_empty_space_lets_go(self, window):
        self._box(window)
        over = self._box(window, start=(150, 150), end=(350, 300), fill="filled")

        self._click(window, 200, 200)
        assert window._canvas.selected is over

        self._click(window, 600, 500)
        assert window._canvas.selected is None

    def test_a_drag_moves_it_as_one_step(self, window):
        mark = self._box(window)

        self._drag(window, (100, 180), (160, 220))

        (moved,) = window._store.marks
        assert abs(moved.start.x() - 160) < 2 and abs(moved.start.y() - 140) < 2
        assert window._canvas.selected is moved
        QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        assert window._store.marks[0] is mark
        assert window._canvas.selected is mark

    def test_a_press_that_hardly_moves_is_no_drag(self, window):
        mark = self._box(window)

        self._drag(window, (100, 180), (101, 180))

        assert window._store.marks[0] is mark

    def test_a_handle_resizes_it(self, window):
        self._box(window)
        self._click(window, 100, 180)

        self._drag(window, (300, 250), (400, 350))

        (changed,) = window._store.marks
        assert abs(changed.end.x() - 400) < 2 and abs(changed.end.y() - 350) < 2
        assert changed.start == QPointF(100, 100)

    def test_one_is_never_resized_away(self, window):
        self._box(window)
        self._click(window, 100, 180)

        self._drag(window, (300, 250), (100, 100))

        box = window._store.marks[0]
        assert shapes.finalize_mark(box) is not None

    def test_delete_and_arrow_keys(self, window):
        self._box(window)
        self._click(window, 100, 180)

        QTest.keyClick(window, Qt.Key.Key_Right)
        QTest.keyClick(window, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
        assert window._store.marks[0].start == QPointF(101, 110)

        QTest.keyClick(window, Qt.Key.Key_Delete)
        assert not window._store and window._canvas.selected is None
        window._store.undo()
        window._store.undo()
        assert window._store.marks[0].start == QPointF(100, 100)

    def test_escape_lets_go_before_it_puts_the_tools_away(self, window):
        self._box(window)
        self._click(window, 100, 180)

        QTest.keyClick(window, Qt.Key.Key_Escape)
        assert window._canvas.selected is None and window._canvas.is_annotating()

        QTest.keyClick(window, Qt.Key.Key_Escape)
        assert not window._canvas.is_annotating()

    def test_the_popover_styles_the_mark_and_not_the_tool(self, window):
        self._box(window)
        before = window.styling.styles.of("rect")
        self._click(window, 100, 180)

        window.styling.mark_styles.update("rect", colour="#00ff00", size=11)
        window.styling.on_changed("rect")

        mark = window._store.marks[0]
        assert mark.colour == QColor("#00ff00") and mark.stroke_width == 11
        assert window.styling.styles.of("rect") == before

    def test_the_dot_shows_the_marks_style(self, window):
        self._box(window)
        assert not window._bar._style_dot.is_stylable

        self._click(window, 100, 180)

        assert window._bar._style_dot.is_stylable
        assert window._bar._style_dot.style.colour == "#ff0000"

    def test_picking_another_tool_lets_go(self, window):
        self._box(window)
        self._click(window, 100, 180)

        window._bar.select_tool("pen")

        assert window._canvas.selected is None

    def test_a_drag_previews_where_it_is_going(self, window):
        self._box(window, fill="filled")
        canvas = window._canvas
        start, end = self._at(window, 200, 200), self._at(window, 500, 400)

        canvas.mousePressEvent(_press(canvas, start.x(), start.y()))
        canvas.mouseMoveEvent(_move(canvas, end.x(), end.y()))
        shot = canvas.grab().toImage()

        scale = shot.devicePixelRatio()
        there = shot.pixelColor((end * scale).toPoint())
        left = shot.pixelColor((self._at(window, 120, 120) * scale).toPoint())
        assert there.red() > there.blue() and left.red() < left.blue()

    def test_a_label_is_retyped_by_a_double_click(self, window):
        mark = shapes.Text(
            colour=QColor("#ff0000"), stroke_width=4, text="one", point=QPointF(200, 200)
        )
        window._store.add(mark)
        middle = mark.chip_rect().center()
        point = self._at(window, middle.x(), middle.y()).toPoint()

        QTest.mouseDClick(window._canvas, Qt.MouseButton.LeftButton, pos=point)
        editor = window._canvas.labels.editor
        assert editor.field.text() == "one"
        editor.field.setText("two")
        editor.commit()

        assert [each.text for each in window._store.marks] == ["two"]

    def test_escape_keeps_the_words_there_were(self, window):
        mark = self._box(window, shapes.Callout, text="one")
        window._canvas.selection.select(mark)

        window._canvas.labels.retype(mark)
        window._canvas.labels.editor.field.setText("two")
        window._canvas.labels.editor.abandon()

        assert window._store.marks[0] is mark and window._canvas.labels.retyped is None

    def test_the_outline_is_in_no_export(self, window):
        self._box(window)
        plain = window._canvas.rendered_image()

        self._click(window, 100, 180)

        assert window._canvas.rendered_image() == plain
