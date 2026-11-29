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
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox

from review_support import (
    _move,
    _press,
    _release,
    make_image,
    qapp,  # noqa: F401 - a fixture
)

from snipux import output as output_module
from snipux import shapes
from snipux.design import tokens
from snipux.marks import MarkStore
from snipux.review import ReviewWindow
from snipux.review.canvas import ImageCanvas
from snipux.toolbar import FloatingBar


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


class TestEditLabel:
    def test_the_button_says_edit_not_annotate(self):
        assert ReviewWindow(make_image())._annotate_button.text() == "Edit"

    def test_and_done_editing_while_editing(self):
        window = ReviewWindow(make_image())

        window._set_annotating(True)

        assert window._annotate_button.text() == "Done editing"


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
