"""The pen and the highlighter."""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from snipux.capture import Frame
from snipux.design.tokens import Metric
from snipux.shapes import Highlighter, Pen, render, render_selection
from tests.shapes_support import BACKGROUND, RED, make_image


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # PySide6 needs a live QApplication before any QImage/QPainter work, even
    # offscreen, matching the convention in test_editor.py/test_overlay.py.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestHighlighterVsPen:
    def test_pen_is_opaque_and_highlighter_blends_with_background(self):
        pen_image = make_image(fill_color=BACKGROUND)
        highlighter_image = make_image(fill_color=BACKGROUND)
        points = [QPointF(10, 50), QPointF(90, 50)]

        pen_result = render(pen_image, [Pen(colour=RED, stroke_width=10, points=points)])
        highlighter_result = render(
            highlighter_image,
            [Highlighter(colour=RED, stroke_width=10, points=points)],
        )

        pen_pixel = pen_result.pixelColor(50, 50)
        highlighter_pixel = highlighter_result.pixelColor(50, 50)

        assert pen_pixel.red() == pytest.approx(255, abs=5)
        assert pen_pixel.green() == pytest.approx(0, abs=5)

        # A blend of RED and white background stays visibly lighter than
        # pure red on every channel that pure red zeroes out.
        assert highlighter_pixel != pen_pixel
        assert highlighter_pixel.green() > pen_pixel.green()
        assert highlighter_pixel.blue() > pen_pixel.blue()


class TestHighlighterGeometry:
    def test_pen_uses_round_caps_and_joins(self):
        shape = Highlighter(colour=RED, stroke_width=8, points=[QPointF(0, 0)])
        pen = shape._pen()
        assert pen.capStyle() == Qt.PenCapStyle.RoundCap
        assert pen.joinStyle() == Qt.PenJoinStyle.RoundJoin

    def test_strokes_at_the_stroke_width_times_tokens_multiplier(self):
        base = make_image()
        stroke_width = 4
        points = [QPointF(10, 50), QPointF(90, 50)]

        result = render(
            base, [Highlighter(colour=RED, stroke_width=stroke_width, points=points)]
        )

        # Band half-width per Metric.HIGHLIGHT_MULT: just inside it must be
        # painted, just outside it must still be the untouched background --
        # pinning the *token-derived* width rather than the old fixed one.
        half_width = stroke_width * Metric.HIGHLIGHT_MULT / 2
        inside_y = 50 - int(half_width) + 1
        outside_y = 50 - int(half_width) - 3

        assert result.pixelColor(50, inside_y) != QColor(BACKGROUND)
        assert result.pixelColor(50, outside_y) == QColor(BACKGROUND)

    def test_blends_at_tokens_alpha(self):
        base = make_image(fill_color=BACKGROUND)
        points = [QPointF(10, 50), QPointF(90, 50)]

        result = render(base, [Highlighter(colour=RED, stroke_width=4, points=points)])

        # RED over white background at Metric.HIGHLIGHT_ALPHA: the
        # background-only channels settle at 255 * (1 - alpha).
        expected_green = round(255 * (1 - Metric.HIGHLIGHT_ALPHA))
        assert result.pixelColor(50, 50).green() == pytest.approx(expected_green, abs=5)


class TestSnappedHighlighter:
    """A highlighter that snapped to text (`snipux.textsnap`) is its bands:
    they are what paints, what exports and what the eraser finds."""

    BAND = QRectF(20, 20, 60, 14)

    def _snapped(self, **changes) -> Highlighter:
        # Its points wander well outside the band, as a hand-drawn sweep does.
        shape = Highlighter(
            colour=RED,
            stroke_width=4,
            points=[QPointF(10, 60), QPointF(90, 5)],
            bands=[QRectF(self.BAND)],
        )
        return replace(shape, **changes)

    def test_it_paints_its_bands_and_not_its_sweep(self):
        image = QImage(100, 80, QImage.Format.Format_RGB32)
        image.fill(BACKGROUND)

        result = render(image, [self._snapped()])

        assert result.pixel(50, 27) != BACKGROUND
        # On the sweep's line, but outside the band.
        assert result.pixel(12, 58) == BACKGROUND

    def test_two_touching_bands_are_filled_once_where_they_meet(self):
        image = QImage(100, 80, QImage.Format.Format_RGB32)
        image.fill(BACKGROUND)
        overlapping = [QRectF(20, 20, 60, 14), QRectF(20, 30, 60, 14)]

        result = render(image, [self._snapped(bands=overlapping)])

        assert result.pixel(50, 32) == result.pixel(50, 24)

    def test_the_eraser_finds_it_on_its_band_and_not_on_its_sweep(self):
        shape = self._snapped()

        assert shape.hit_test(QPointF(50, 27))
        assert not shape.hit_test(QPointF(12, 58))

    def test_an_export_moves_its_bands_with_the_selection(self):
        # A 2x frame: the selection's origin comes off and every length
        # doubles, bands included.
        image = QImage(200, 160, QImage.Format.Format_RGB32)
        image.fill(BACKGROUND)
        frame = Frame(image=image, logical_origin=QPointF(0, 0), logical_size=QSizeF(100, 80))
        selection = QRectF(10, 10, 80, 60)

        result = render_selection(frame, [self._snapped()], selection)

        # The band's middle, (50, 27) on screen, is (80, 34) in the export.
        assert result.pixel(80, 34) != BACKGROUND
        assert result.pixel(4, 4) == BACKGROUND


class TestHighlighterRestoresOpacity:
    """The class docstring promised opacity never bleeds past its own
    draw(). It set 1.0 on the way out instead of restoring, so a caller that
    had its own opacity -- Watermark.paint multiplies into one -- lost it
    for every shape after the first highlighter.
    """

    def test_the_callers_opacity_survives(self):
        image = QImage(40, 30, QImage.Format.Format_RGB32)
        image.fill(0xFF000000)
        painter = QPainter(image)
        painter.setOpacity(0.5)
        highlighter = Highlighter(
            colour=QColor("#ffff00"), stroke_width=4.0,
            points=[QPointF(2, 2), QPointF(20, 20)],
        )

        highlighter.draw(painter)
        left_with = painter.opacity()
        painter.end()

        assert left_with == pytest.approx(0.5)


class TestKindsOfPen:
    def _drawn(self, kind: str, opacity: float = 1.0) -> QImage:
        image = make_image(fill_color=BACKGROUND)
        pen = Pen(
            colour=QColor("#000000"), stroke_width=6,
            points=[QPointF(10, 30), QPointF(60, 30), QPointF(90, 32)],
            kind=kind, opacity=opacity,
        )
        return render(image, [pen])

    def test_each_kind_draws_differently(self):
        drawn = {kind: self._drawn(kind) for kind in ("pen", "pencil", "marker")}

        assert drawn["pen"] != drawn["pencil"]
        assert drawn["pen"] != drawn["marker"]

    def test_the_pencil_is_thinner_and_the_marker_broader(self):
        pen = Pen(colour=RED, stroke_width=6, points=[QPointF(0, 0)])

        assert replace(pen, kind="pencil").drawn_width() < pen.drawn_width()
        assert replace(pen, kind="marker").drawn_width() > pen.drawn_width()

    def test_opacity_lets_the_background_through(self):
        solid = self._drawn("pen").pixelColor(60, 30)
        faint = self._drawn("pen", 0.5).pixelColor(60, 30)

        assert solid.lightness() < faint.lightness() < QColor(BACKGROUND).lightness()
