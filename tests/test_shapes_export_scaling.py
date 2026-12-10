"""A mark exports at the size the screen drew it."""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import QPointF, QRectF, QSizeF
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from snipux.capture import Frame
from snipux.design.tokens import Metric
from snipux.shapes import (
    Arrow,
    Blur,
    Callout,
    Crop,
    Ellipse,
    Highlighter,
    Line,
    Pen,
    Pixelate,
    Rectangle,
    Shape,
    Spotlight,
    StepMarker,
    Text,
    render_selection,
    transformed,
)
from tests.shapes_support import (
    BLUE,
    RED,
    half_max_width,
    ink_edges,
    make_gradient_image,
    make_image,
    painted_extent,
)


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # PySide6 needs a live QApplication before any QImage/QPainter work, even
    # offscreen, matching the convention in test_editor.py/test_overlay.py.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestStyledExport:
    """#65: a mark's fill and line style export exactly as they paint."""

    def styled_marks(self):
        return [
            Rectangle(colour=RED, stroke_width=3, start=QPointF(30, 30), end=QPointF(110, 90),
                      fill="both", dash="dashed"),
            Ellipse(colour=BLUE, stroke_width=5, start=QPointF(60, 60), end=QPointF(170, 150),
                    fill="filled"),
            Line(colour=RED, stroke_width=2, start=QPointF(20, 170), end=QPointF(180, 170),
                 dash="dotted"),
            Arrow(colour=BLUE, stroke_width=4, start=QPointF(40, 120), end=QPointF(160, 40),
                  dash="dashed"),
        ]

    def test_export_matches_the_on_screen_render(self):
        # The overlay paints marks straight over the frame, in window
        # coordinates; the export maps them into the crop first. At 1:1 the
        # two must agree to the pixel, which holds only if that mapping
        # carries every mark's style across with its points.
        frame = Frame(
            image=make_image(size=(200, 200)), logical_origin=QPointF(0, 0),
            logical_size=QSizeF(200, 200),
        )
        selection = QRectF(10, 20, 180, 170)
        marks = self.styled_marks()

        on_screen = QImage(frame.image)
        painter = QPainter(on_screen)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for mark in marks:
            mark.draw(painter)
        painter.end()

        exported = render_selection(frame, marks, selection)

        expected = on_screen.copy(selection.toRect())
        assert exported.convertToFormat(expected.format()) == expected

    def test_an_export_from_a_scaled_monitor_lays_its_dashes_where_the_screen_did(self):
        # On a 1.5x monitor the overlay paints in logical pixels and the
        # window's device makes them physical, so a 9px dash covers 13.5 of
        # the frame's pixels. The export must lay each dash over that same
        # stretch of the picture. Only where ink starts and stops along the
        # line is compared here; its width is TestExportedLengths' to check.
        image = make_image(size=(300, 150))
        frame = Frame(image=image, logical_origin=QPointF(0, 0), logical_size=QSizeF(200, 100))
        line = Line(
            colour=RED, stroke_width=2, start=QPointF(10, 50), end=QPointF(190, 50), dash="dashed"
        )

        on_screen = QImage(image)
        on_screen.setDevicePixelRatio(1.5)
        painter = QPainter(on_screen)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        line.draw(painter)
        painter.end()

        exported = render_selection(frame, [line], QRectF(0, 0, 200, 100))

        row = 75  # logical y=50, read in the frame's own pixels
        screen_edges = ink_edges(on_screen, row, 15, 285)
        export_edges = ink_edges(exported, row, 15, 285)
        assert len(screen_edges) == len(export_edges) > 10
        assert all(abs(seen - saved) <= 1 for seen, saved in zip(screen_edges, export_edges))


class TestExportedLengths:
    """#72: a mark exports at the size the screen drew it -- every length it
    paints with, not only its points.

    "The screen" is what the overlay's ink layer does: each mark's own
    draw() onto a device at a 1.5 pixel ratio, which turns its logical
    pixels physical. The export is render_selection over a frame holding
    those same physical pixels. Both are measured in physical pixels.
    """

    RATIO = 1.5
    LOGICAL = QSizeF(200, 120)
    PHYSICAL = (300, 180)

    def on_screen(self, mark: Shape, ratio: float = RATIO, size=PHYSICAL) -> QImage:
        image = make_image(size=size)
        image.setDevicePixelRatio(ratio)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        mark.draw(painter)
        painter.end()
        return image

    def frame(self, image: QImage | None = None) -> Frame:
        if image is None:
            image = make_image(size=self.PHYSICAL)
        return Frame(image=image, logical_origin=QPointF(0, 0), logical_size=self.LOGICAL)

    def exported(self, mark: Shape) -> QImage:
        return render_selection(self.frame(), [mark], QRectF(QPointF(0, 0), self.LOGICAL))

    # Each stroke, and a run of physical pixels straight across it: row 90
    # (logical y=60) through an upright stroke, or column 90 through the
    # arrow's level shaft.
    STROKES = {
        "line": (
            lambda width: Line(
                colour=RED, stroke_width=width, start=QPointF(100, 20), end=QPointF(100, 100)
            ),
            [(x, 90) for x in range(120, 180)],
        ),
        "rectangle": (
            lambda width: Rectangle(
                colour=RED, stroke_width=width, start=QPointF(40, 20), end=QPointF(160, 100)
            ),
            [(x, 90) for x in range(30, 90)],
        ),
        "ellipse": (
            lambda width: Ellipse(
                colour=RED, stroke_width=width, start=QPointF(40, 20), end=QPointF(160, 100)
            ),
            [(x, 90) for x in range(30, 90)],
        ),
        "pen": (
            lambda width: Pen(
                colour=RED, stroke_width=width, points=[QPointF(100, 20), QPointF(100, 100)]
            ),
            [(x, 90) for x in range(120, 180)],
        ),
        "highlighter": (
            lambda width: Highlighter(
                colour=RED, stroke_width=width, points=[QPointF(100, 20), QPointF(100, 100)]
            ),
            [(x, 90) for x in range(90, 210)],
        ),
        "arrow": (
            lambda width: Arrow(
                colour=RED, stroke_width=width, start=QPointF(20, 60), end=QPointF(180, 60)
            ),
            [(90, y) for y in range(60, 120)],
        ),
    }

    @pytest.mark.parametrize("width", [2, 5, 6, 12])
    @pytest.mark.parametrize("kind", list(STROKES))
    def test_a_stroke_exports_as_wide_as_the_screen_drew_it(self, kind, width):
        make, across = self.STROKES[kind]
        mark = make(width)
        logical_width = width * (Metric.HIGHLIGHT_MULT if kind == "highlighter" else 1)

        seen = half_max_width(self.on_screen(mark), across)
        saved = half_max_width(self.exported(mark), across)

        assert abs(seen - logical_width * self.RATIO) <= 1
        assert abs(saved - seen) <= 1

    @pytest.mark.parametrize("width", [2, 6])
    def test_an_arrowhead_exports_the_size_the_screen_drew_it(self, width):
        # At 2 the head is all floor, and a floor is a length in its own
        # right: scaling the stroke alone would leave it behind.
        arrow = Arrow(colour=RED, stroke_width=width, start=QPointF(20, 60), end=QPointF(180, 60))
        head_length = max(Arrow.HEAD_LENGTH_MIN, width * Arrow.HEAD_LENGTH_FACTOR)
        half_width = max(Arrow.HEAD_HALF_WIDTH_MIN, width * Arrow.HEAD_HALF_WIDTH_FACTOR)
        # Straight down through the head, a tenth of its length short of the base.
        x = round((180 - head_length * 0.9) * self.RATIO)
        down = [(x, y) for y in range(20, 160)]

        seen = half_max_width(self.on_screen(arrow), down)
        saved = half_max_width(self.exported(arrow), down)

        assert abs(seen - 2 * 0.9 * half_width * self.RATIO) <= 2
        assert abs(saved - seen) <= 1

    @pytest.mark.parametrize("width", [2, 5, 8])
    @pytest.mark.parametrize("kind", ["text", "step", "crop", "callout"])
    def test_a_label_badge_or_dashed_box_exports_the_size_the_screen_drew_it(self, kind, width):
        mark = {
            "text": lambda: Text(
                colour=RED, stroke_width=width, text="Label gy", point=QPointF(20, 20)
            ),
            "step": lambda: StepMarker(
                colour=BLUE, stroke_width=width, point=QPointF(100, 60), number=3
            ),
            "crop": lambda: Crop(
                colour=RED, stroke_width=width, start=QPointF(30, 20), end=QPointF(170, 100)
            ),
            "callout": lambda: Callout(
                colour=RED, stroke_width=width, start=QPointF(20, 20), end=QPointF(70, 40),
                text="Hi",
            ),
        }[kind]()

        seen_pixels, seen_width, seen_height = painted_extent(self.on_screen(mark))
        saved_pixels, saved_width, saved_height = painted_extent(self.exported(mark))

        # A font's pixel size is whole pixels, so at 1.5x a 15px label
        # exports at 22 where the screen drew 22.5: a pixel or two out,
        # where an unscaled label comes out a third smaller. That rounding
        # grows with the label, and hinting at the two sizes differs by
        # font: one Windows desk drew "Label gy" 84px on screen
        # and 79px exported. So the slack is a share of the size, still far
        # short of the third an unscaled export loses.
        assert abs(saved_width - seen_width) <= max(3, seen_width * 0.08)
        assert abs(saved_height - seen_height) <= max(3, seen_height * 0.08)
        # Its ink too -- but glyphs rasterised through a scaled painter and at
        # a larger pixel size are not the same pixels, and how far apart they
        # land depends on the font and the platform's rasteriser: up to 8% in
        # DejaVu Sans and 6.3% on Windows, where 6% had been allowed. A label
        # exported unscaled is 55% short, so 15% still catches it.
        assert abs(saved_pixels - seen_pixels) <= seen_pixels * 0.15

    @pytest.mark.parametrize("kind", [Blur, Pixelate, Spotlight])
    def test_blur_strength_stays_in_the_frames_own_pixels(self, kind):
        # The overlay bakes a blur (or a spotlight's dim) into the frozen
        # frame itself: the mark mapped into the frame's physical pixels,
        # strength as it stands. An export that scaled strength with the
        # lengths would come out blockier -- or, for a spotlight, dimmer or
        # fainter -- than the screen.
        image = make_gradient_image(size=self.PHYSICAL)
        mark = kind(
            colour=RED, stroke_width=4, start=QPointF(30, 20), end=QPointF(150, 90), strength=8
        )

        baked = replace(
            mark,
            start=QPointF(30 * self.RATIO, 20 * self.RATIO),
            end=QPointF(150 * self.RATIO, 90 * self.RATIO),
        ).apply(image)
        exported = render_selection(
            self.frame(image), [mark], QRectF(QPointF(0, 0), self.LOGICAL)
        )

        assert exported.convertToFormat(baked.format()) == baked

    def test_exporting_leaves_the_marks_themselves_at_screen_size(self):
        # The overlay keeps its marks and repaints them after an export; one
        # stretched in place would thicken the screen's ink every time.
        line = Line(colour=RED, stroke_width=6, start=QPointF(100, 20), end=QPointF(100, 100))
        before = self.on_screen(line)

        self.exported(line)

        assert line.length_scale == 1.0
        assert self.on_screen(line) == before

    @pytest.mark.parametrize("width", [2, 6])
    def test_at_1x_an_export_is_exactly_the_screens_pixels(self, width):
        # The crop's ratio is exactly 1.0 there, and a length times 1.0 is
        # itself. TestStyledExport covers the two-point shapes; these are
        # the marks whose other lengths -- a highlighter's widening, an
        # arrowhead, a label's type and chip, a badge -- now scale too.
        frame = Frame(
            image=make_image(size=(200, 120)), logical_origin=QPointF(0, 0),
            logical_size=QSizeF(200, 120),
        )
        selection = QRectF(10, 20, 180, 90)
        marks = [
            Pen(colour=RED, stroke_width=width,
                points=[QPointF(20, 30), QPointF(60, 80), QPointF(150, 40)]),
            Highlighter(colour=BLUE, stroke_width=width,
                        points=[QPointF(20, 90), QPointF(120, 50)]),
            Arrow(colour=BLUE, stroke_width=width, start=QPointF(30, 100), end=QPointF(170, 40)),
            Text(colour=RED, stroke_width=width, text="Hi gy", point=QPointF(30, 40)),
            StepMarker(colour=BLUE, stroke_width=width, point=QPointF(140, 60), number=2),
            Callout(colour=RED, stroke_width=width, start=QPointF(30, 20), end=QPointF(80, 50),
                    text="Hi"),
        ]

        for mark in marks:
            expected = self.on_screen(mark, ratio=1.0, size=(200, 120)).copy(selection.toRect())
            exported = render_selection(frame, [mark], selection)
            assert exported.convertToFormat(expected.format()) == expected, type(mark).__name__


class TestCalloutExportScaling:
    """#105: exported at 1.0 and 1.5 scaling, the words are the same size
    relative to their body. Exported through `render_selection` itself, the
    way a copy is, and measured off the pixels: the body is everything
    painted, the words only what is red.
    """

    WORDS = "Point then place these words"

    def exported(self, ratio: float) -> QImage:
        logical = QSizeF(320, 160)
        frame = Frame(
            image=make_image(size=(round(320 * ratio), round(160 * ratio))),
            logical_origin=QPointF(0, 0), logical_size=logical,
        )
        mark = Callout(
            colour=RED, stroke_width=4, start=QPointF(10, 20), end=QPointF(40, 60),
            text=self.WORDS,
        )
        return render_selection(frame, [mark], QRectF(QPointF(0, 0), logical))

    @staticmethod
    def red_extent(image: QImage) -> tuple[int, int]:
        xs, ys = [], []
        for y in range(image.height()):
            for x in range(image.width()):
                colour = image.pixelColor(x, y)
                if colour.red() > 150 and colour.green() < 90 and colour.blue() < 90:
                    xs.append(x)
                    ys.append(y)
        return max(xs) - min(xs) + 1, max(ys) - min(ys) + 1

    @pytest.mark.parametrize("ratio", [1.0, 1.5])
    def test_the_body_is_drawn_at_the_scale_of_the_export(self, ratio):
        _pixels, width, height = painted_extent(self.exported(ratio))
        _pixels, width_1x, height_1x = painted_extent(self.exported(1.0))

        assert width == pytest.approx(width_1x * ratio, rel=0.08)
        assert height == pytest.approx(height_1x * ratio, rel=0.08)

    def test_the_words_are_the_same_size_relative_to_the_body(self):
        def ratios(image: QImage) -> tuple[float, float]:
            _pixels, body_width, body_height = painted_extent(image)
            words_width, words_height = self.red_extent(image)
            return words_width / body_width, words_height / body_height

        across_1x, down_1x = ratios(self.exported(1.0))
        across, down = ratios(self.exported(1.5))

        assert across == pytest.approx(across_1x, rel=0.06)
        assert down == pytest.approx(down_1x, rel=0.1)

    def test_the_font_and_the_body_scale_together(self):
        callout = Callout(
            colour=RED, stroke_width=4, start=QPointF(20, 20), end=QPointF(160, 100), text="Hi",
        )

        def ratio_at(scale: float) -> float:
            mapped = transformed(
                callout, lambda p: QPointF(p.x() * scale, p.y() * scale), scale
            )
            return mapped._font().pixelSize() / mapped.body_rect().height()

        assert ratio_at(1.5) == pytest.approx(ratio_at(1.0), rel=0.05)
