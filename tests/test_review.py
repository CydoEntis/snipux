"""Tests for `snipux/review` -- the review window from
`docs/design/handoff-windows.md` section 3.

The load-bearing claim these protect is that Annotate mode is not a second
editor: it drives the same `MarkStore`,
and the only differences the design allows are the missing capture chip and
the `Done` trailing action.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from review_support import (
    _move,
    _press,
    _release,
    make_image,
    qapp,  # noqa: F401 - a fixture
)

from snipux import output as output_module
from snipux import setup_desktop, shapes
from snipux.design import tokens
from snipux.marks import MarkStore
from snipux.review import ReviewWindow
from snipux.review.canvas import ImageCanvas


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

        assert "Saved" in window.status.label.text()

    def test_a_copied_snip_says_it_is_not_on_disk(self):
        # The distinction that matters: a copied snip is one clipboard write
        # away from being gone.
        window = ReviewWindow(make_image())

        assert "not saved" in window.status.label.text().lower()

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
        assert not ReviewWindow(make_image()).footer_bar.folder_action.isEnabled()
        assert ReviewWindow(
            make_image(), saved_path=tmp_path / "shot.png"
        ).footer_bar.folder_action.isEnabled()


class TestTheTitleSaysHowBigItIs:
    def test_the_pictures_own_pixels(self):
        assert "1377 × 936" in ReviewWindow(make_image(1377, 936)).title_detail.text()


class TestAnnotateMode:
    """The design's central constraint: this reveals the overlay's own bar,
    and must not become a second editor.
    """

    def test_the_tools_are_out_as_soon_as_there_is_a_picture(self):
        window = ReviewWindow(make_image())

        assert window._bar.isVisibleTo(window)
        assert window._bar.active_tool == tokens.SELECT_TOOL

    def test_and_not_before(self):
        assert ReviewWindow()._bar.isHidden()

    def test_drawing_flips_the_status_to_edited(self):
        window = ReviewWindow(make_image())
        window._set_annotating(True)

        window._store.add(
            shapes.Pen(colour=QColor("#fff"), stroke_width=4, points=[QPointF(1, 1)])
        )

        assert "Unsaved changes" in window.status.label.text()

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
        stops = tokens.WinMetric.ZOOM_STOPS
        low, high = stops[0], stops[-1]

        canvas.set_zoom(5)
        assert canvas.zoom == low

        canvas.set_zoom(5000)
        assert canvas.zoom == high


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

        assert "Saved to" in window.status.reported
        assert window.status.reported_file == tmp_path / "shot.png"


class TestToastClearsTheBar:
    """A toast under the bar shows as a dark sliver poking out from it, which
    reads as a rendering fault rather than a message.
    """

    def _window(self):
        window = ReviewWindow(make_image(900, 600))
        window.resize(1020, 700)
        window.show()
        return window

    def test_it_uses_the_canvas_floor(self):
        setup_desktop.save_toast_place("bottom_centre")
        window = self._window()

        window.copy()

        gap = window._bar.geometry().top() - window._toast.geometry().bottom()
        assert 0 <= gap < 60

    def test_while_editing_it_sits_clear_of_the_bar(self):
        window = self._window()
        window._set_annotating(True)

        window.copy()

        assert not window._toast.geometry().intersects(window._bar.geometry())

    def test_it_also_clears_an_open_style_popover(self):
        window = self._window()
        window._set_annotating(True)
        window._on_tool_requested("pen", True)
        popover = window.styling.popover.geometry()
        assert window.styling.popover.isVisible()

        window.copy()

        assert not window._toast.geometry().intersects(popover)


class TestUndoWorksInTheEditor:
    """The bar's Undo and Redo were built disabled and nothing in this
    window ever enabled them, and Ctrl+Z was not handled at all -- though
    both tooltips name it."""

    @staticmethod
    def _pen():
        return shapes.Pen(colour=QColor("#fff"), stroke_width=4, points=[QPointF(1, 1)])

    def test_the_buttons_follow_what_can_be_undone(self):
        window = ReviewWindow(make_image(100, 100))
        assert not window._bar.undo_button.isEnabled()

        window._store.add(self._pen())

        assert window._bar.undo_button.isEnabled()
        assert not window._bar.can_redo

        window._bar.undoRequested.emit()

        assert len(window._store) == 0
        assert not window._bar.undo_button.isEnabled()
        assert window._bar.can_redo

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

        assert window._bar.undo_button.isEnabled()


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


class TestTheFooterSaysWhatIsSo:
    def test_opened_changed_and_saved(self, tmp_path):
        path = tmp_path / "shot.png"
        make_image(100, 100).save(str(path))
        window = ReviewWindow(make_image(100, 100), saved_path=path)
        assert window.status.outcome.word == "Opened from"

        window._on_edited()
        assert window.status.outcome.word == "Saves to"

        window.save()
        assert (window.status.outcome.word, window.status.outcome.written) == ("Saved in", True)
