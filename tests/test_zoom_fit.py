"""A picture fitted to its canvas, and the zoom box over it, in the image
editor and the video editor alike.

The zoom is the real one here: 100% is one of the picture's pixels to one
logical pixel of the canvas. Until a zoom is chosen by hand the picture is
fitted -- larger than its own pixels or smaller -- and refitted as the canvas
changes size.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from review_support import make_image, qapp  # noqa: F401 - a fixture

from snipux.design import tokens
from snipux.marks import MarkStore
from snipux.player.canvas import VideoCanvas
from snipux.review import ReviewWindow
from snipux.review.canvas import ImageCanvas
from snipux.winchrome import ZoomBadge

_MARGIN = 32
_STOPS = tokens.WinMetric.ZOOM_STOPS


def _video(width, height, canvas_size=(900, 500)) -> VideoCanvas:
    canvas = VideoCanvas(MarkStore())
    canvas.resize(*canvas_size)
    frame = QImage(width, height, QImage.Format.Format_RGB32)
    frame.fill(QColor("#3366aa"))
    canvas.set_frame(frame)
    return canvas


def _image(width, height, canvas_size=(900, 500)) -> ImageCanvas:
    canvas = ImageCanvas(make_image(width, height), MarkStore())
    canvas.resize(*canvas_size)
    return canvas


def _fits_snugly(canvas) -> bool:
    """Whole, with the margin on two opposite sides and at least that on the
    other two."""
    rect, width, height = canvas.picture_rect(), canvas.width(), canvas.height()
    sides = (rect.left(), width - rect.right(), rect.top(), height - rect.bottom())
    snug_across = sides[0] == pytest.approx(_MARGIN, abs=0.5) == sides[1]
    snug_down = sides[2] == pytest.approx(_MARGIN, abs=0.5) == sides[3]
    return min(sides) >= _MARGIN - 0.5 and (snug_across or snug_down)


@pytest.mark.parametrize("make", [_video, _image])
class TestFitting:
    def test_a_small_picture_is_scaled_up_to_fit(self, make):
        canvas = make(262, 204)

        assert canvas.fitted
        assert canvas.zoom > 100
        assert _fits_snugly(canvas)

    def test_a_big_picture_is_scaled_down_to_fit(self, make):
        canvas = make(1920, 1080)

        assert canvas.zoom < 100
        assert _fits_snugly(canvas)

    def test_the_aspect_is_kept(self, make):
        canvas = make(908, 618)
        rect = canvas.picture_rect()

        assert rect.width() / rect.height() == pytest.approx(908 / 618, rel=1e-3)

    def test_it_refits_as_the_canvas_is_resized(self, make):
        canvas = make(908, 618, (900, 500))
        before = canvas.zoom

        canvas.resize(1400, 900)

        assert canvas.zoom > before
        assert _fits_snugly(canvas)

    def test_a_zoom_chosen_by_hand_stays_through_a_resize(self, make):
        canvas = make(908, 618)
        canvas.set_zoom(100)

        canvas.resize(1400, 900)

        assert not canvas.fitted
        assert canvas.zoom == 100
        assert canvas.picture_rect().width() == pytest.approx(908)

    def test_fit_undoes_a_zoom_chosen_by_hand(self, make):
        canvas = make(908, 618)
        fitted = canvas.zoom
        canvas.set_zoom(300)

        canvas.fit()

        assert canvas.fitted and canvas.zoom == fitted

    def test_a_tiny_picture_is_blown_up_no_further_than_the_cap(self, make):
        canvas = make(16, 12)

        assert canvas.zoom == tokens.WinMetric.ZOOM_FIT_MAX

    def test_the_canvas_says_when_its_zoom_changes(self, make):
        canvas = make(908, 618)
        canvas.show()
        said = []
        canvas.zoomShown.connect(lambda percent, fitted: said.append((percent, fitted)))

        canvas.resize(1400, 900)
        resized = canvas.zoom
        canvas.set_zoom(200)
        canvas.fit()

        assert said == [(resized, True), (200, False), (resized, True)]
        canvas.close()


@pytest.mark.parametrize("make", [_video, _image])
class TestCoordinatesAtEveryFit:
    """What is drawn on the picture is in its own pixels, wherever and
    however big the picture is on screen."""

    @pytest.mark.parametrize("size", [(262, 204), (908, 618), (1920, 1080)])
    @pytest.mark.parametrize("canvas_size", [(500, 300), (900, 500), (1500, 1000)])
    def test_a_picture_pixel_lands_on_the_same_picture_pixel(self, make, size, canvas_size):
        canvas = make(*size, canvas_size)
        rect, scale = canvas.picture_rect(), canvas.scale()

        # In the picture's pixels, then in the canvas's logical pixels.
        corner = QPointF(size[0], size[1])
        on_screen = canvas.to_widget(corner)

        assert on_screen.x() == pytest.approx(rect.right(), abs=0.01)
        assert on_screen.y() == pytest.approx(rect.bottom(), abs=0.01)
        assert canvas.to_image(rect.center()).x() == pytest.approx(size[0] / 2, abs=0.01)
        assert scale == pytest.approx(rect.width() / size[0])

    def test_a_crop_being_set_spans_the_whole_picture(self, make):
        canvas = make(262, 204)
        canvas.crop.begin()
        rect = canvas.picture_rect()

        box = canvas.crop.box
        assert canvas.to_widget(box.topLeft()) == rect.topLeft()
        assert canvas.to_widget(box.bottomRight()).x() == pytest.approx(rect.right())


class TestTheBadge:
    def _badge(self, percent=63, fitted=True) -> tuple[ZoomBadge, list]:
        badge = ZoomBadge()
        asked: list = []
        badge.zoomChanged.connect(lambda percent: asked.append(percent))
        badge.fitRequested.connect(lambda: asked.append("fit"))
        badge.show_zoom(percent, fitted)
        return badge, asked

    def test_it_shows_the_real_percentage_and_that_it_fits(self):
        badge, _asked = self._badge(63, True)

        assert badge._percent.text() == "63%"
        assert badge._fit.text() == "Fit"
        assert badge._fit._colour == tokens.Color.ACCENT

    def test_fit_is_not_lit_once_a_zoom_is_chosen(self):
        badge, _asked = self._badge(150, False)

        assert badge._fit._colour != tokens.Color.ACCENT

    def test_plus_and_minus_go_to_the_next_stop(self):
        badge, asked = self._badge(63, True)

        QTest.mouseClick(badge._plus, Qt.MouseButton.LeftButton)
        QTest.mouseClick(badge._minus, Qt.MouseButton.LeftButton)

        assert asked == [75, 50]

    def test_a_click_on_the_percentage_is_100_from_the_fit_and_the_fit_from_a_zoom(self):
        badge, asked = self._badge(63, True)
        QTest.mouseClick(badge._percent, Qt.MouseButton.LeftButton)
        badge.show_zoom(100, False)
        QTest.mouseClick(badge._percent, Qt.MouseButton.LeftButton)

        assert asked == [100, "fit"]

    def test_fit_asks_for_the_fit(self):
        badge, asked = self._badge(300, False)

        QTest.mouseClick(badge._fit, Qt.MouseButton.LeftButton)

        assert asked == ["fit"]

    def test_each_end_dims_where_there_is_nowhere_further_to_go(self):
        badge, asked = self._badge(_STOPS[0], False)
        assert not badge._minus._enabled_look and badge._plus._enabled_look
        QTest.mouseClick(badge._minus, Qt.MouseButton.LeftButton)

        badge.show_zoom(_STOPS[-1], False)
        assert badge._minus._enabled_look and not badge._plus._enabled_look
        QTest.mouseClick(badge._plus, Qt.MouseButton.LeftButton)

        assert asked == []


class TestTheImageEditor:
    """The badge and the canvas, wired in the window."""

    @pytest.fixture
    def window(self):
        window = ReviewWindow(make_image(400, 300))
        window.resize(1000, 700)
        window.show()
        QApplication.processEvents()
        yield window
        window.discard_unsaved_work()
        window.close()

    def test_it_opens_fitted_and_the_badge_says_how_big(self, window):
        canvas, badge = window._canvas, window._zoom_badge

        assert canvas.fitted and canvas.zoom > 100
        assert badge._percent.text() == f"{canvas.zoom}%"
        assert badge.fitted

    def test_plus_actually_enlarges_the_drawn_image(self, window):
        before = window._canvas.document_rect().width()

        QTest.mouseClick(window._zoom_badge._plus, Qt.MouseButton.LeftButton)

        assert not window._canvas.fitted
        assert window._canvas.document_rect().width() > before
        assert window._zoom_badge._percent.text() == f"{window._canvas.zoom}%"

    def test_the_badge_follows_a_resize_while_fitted(self, window):
        before = window._zoom_badge.zoom

        window.resize(1400, 1000)
        QApplication.processEvents()

        assert window._zoom_badge.zoom == window._canvas.zoom != before

    def test_ctrl_1_is_actual_size_and_ctrl_0_the_fit(self, window):
        canvas = window._canvas
        QTest.keyClick(window, Qt.Key.Key_1, Qt.KeyboardModifier.ControlModifier)
        assert canvas.zoom == 100 and not canvas.fitted

        QTest.keyClick(window, Qt.Key.Key_0, Qt.KeyboardModifier.ControlModifier)
        assert canvas.fitted

    def test_zooming_repaints_the_canvas_differently(self, window):
        before = window._canvas.grab().toImage()

        QTest.mouseClick(window._zoom_badge._percent, Qt.MouseButton.LeftButton)

        assert window._canvas.grab().toImage() != before

    def test_another_picture_opens_fitted(self, window):
        window._canvas.set_zoom(300)

        window._canvas.set_image(make_image(1600, 1200), MarkStore())

        assert window._canvas.fitted
        assert window._zoom_badge.zoom == window._canvas.zoom


def test_the_video_canvas_reads_its_size_from_the_first_frame():
    canvas = VideoCanvas(MarkStore())
    canvas.resize(900, 500)
    canvas.set_source_size(QSize(262, 204))

    assert canvas.fitted and canvas.zoom > 100
