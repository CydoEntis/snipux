"""The watermark (#69)."""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import QPointF, QRect, QRectF, QSizeF
from PySide6.QtGui import QColor, QFontDatabase, QImage, QPainter
from PySide6.QtWidgets import QApplication

from snipux.capture import Frame
from snipux.design.tokens import WATERMARK, WatermarkMetric
from snipux.shapes import Line, Watermark, render_selection
from tests.shapes_support import (
    BACKGROUND,
    BLUE,
    MAGENTA,
    assert_edges_near,
    colour_bounds,
    make_image,
    solid_image,
)


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # PySide6 needs a live QApplication before any QImage/QPainter work, even
    # offscreen, matching the convention in test_editor.py/test_overlay.py.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestWatermark:
    """#69: a mark stamped once over a whole capture. Laid out by one rule,
    in logical pixels against the capture, for the preview and the export
    alike."""

    AREA = QRectF(0, 0, 400, 300)

    @pytest.mark.parametrize(
        "corner,left,top",
        [
            ("tl", 14, 14),
            ("tr", 400 - 14 - 40, 14),
            ("bl", 14, 300 - 14 - 20),
            ("br", 400 - 14 - 40, 300 - 14 - 20),
        ],
    )
    def test_each_corner_sits_the_inset_in_from_that_corner(self, corner, left, top):
        # A 400x300 capture's shorter side is 300, and 5% of it is under the
        # floor: the mark is 20 high, and a 2:1 image 40 wide.
        mark = Watermark(corner=corner, opacity=100, image=solid_image(200, 100))

        assert WATERMARK["inset"] == 14
        assert mark.rect(self.AREA) == QRectF(left, top, 40, 20)

    @pytest.mark.parametrize(
        "size,height",
        [((200, 200), WatermarkMetric.MARK_H_MIN), ((2000, 1000), 50), ((4000, 3000), WatermarkMetric.MARK_H_MAX)],
    )
    def test_its_height_follows_the_capture_between_a_floor_and_a_ceiling(self, size, height):
        mark = Watermark(corner="br", opacity=70, image=solid_image(1000, 1000))

        assert mark.rect(QRectF(0, 0, *size)).height() == pytest.approx(height)

    def test_an_image_is_never_stretched_past_its_own_pixels(self):
        mark = Watermark(corner="br", opacity=70, image=solid_image(30, 15))

        # 5% of a 1000px side is 50, and the image has 15 rows to give.
        assert mark.rect(QRectF(0, 0, 2000, 1000)).size() == QSizeF(30, 15)
        # On a 1.5x frame those 15 rows are 10 logical pixels, whichever space
        # the mark is painted in: the overlay's logical one...
        assert mark.rect(QRectF(0, 0, 2000, 1000), 1.0, 1.5).size() == QSizeF(20, 10)
        # ...or the export's physical one, where they are 15 again.
        assert mark.rect(QRectF(0, 0, 3000, 1500), 1.5).size() == QSizeF(30, 15)

    def test_a_wide_image_is_held_to_a_share_of_the_capture(self):
        mark = Watermark(corner="br", opacity=70, image=solid_image(2000, 100))

        rect = mark.rect(QRectF(0, 0, 800, 600))

        assert rect.width() == pytest.approx(800 * WatermarkMetric.MARK_W_SHARE)
        assert rect.width() / rect.height() == pytest.approx(20)

    def test_it_always_fits_inside_a_small_captures_insets(self):
        mark = Watermark(corner="tl", opacity=70, image=solid_image(100, 100))

        # 60x40 leaves 32x12 inside the insets, and the square shrinks to fit.
        assert mark.rect(QRectF(0, 0, 60, 40)) == QRectF(14, 14, 12, 12)

    def test_a_capture_with_no_room_inside_its_insets_gets_no_mark(self):
        mark = Watermark(corner="br", opacity=70, text="acme")

        assert mark.rect(QRectF(0, 0, 28, 200)) is None

    def test_the_inset_and_the_size_scale_into_physical_pixels(self):
        mark = Watermark(corner="br", opacity=70, image=solid_image(400, 200))

        logical = mark.rect(QRectF(0, 0, 400, 300))
        physical = mark.rect(QRectF(0, 0, 600, 450), 1.5)

        assert logical == QRectF(346, 266, 40, 20)
        assert physical == QRectF(519, 399, 60, 30)

    def test_a_text_mark_grows_with_its_height(self):
        text = "acme · internal"

        small = Watermark(corner="br", opacity=70, text=text).rect(self.AREA)
        large = Watermark(corner="br", opacity=70, text=text).rect(QRectF(0, 0, 2000, 1000))

        assert small.height() == WatermarkMetric.MARK_H_MIN
        assert large.height() == 50
        assert small.width() > small.height()
        assert large.width() / small.width() == pytest.approx(50 / 20, rel=0.15)

    def test_text_too_long_for_the_capture_is_elided_to_fit(self):
        mark = Watermark(corner="bl", opacity=70, text="an extremely long watermark " * 10)

        rect = mark.rect(QRectF(0, 0, 300, 200))

        assert rect.left() == 14
        assert rect.right() <= 300 - 14

    def test_a_text_mark_paints_its_plate_in_the_corner(self):
        image = make_image(size=(400, 300))
        mark = Watermark(corner="br", opacity=100, text="acme · internal")
        rect = mark.rect(self.AREA)

        painter = QPainter(image)
        mark.paint(painter, self.AREA)
        painter.end()

        # The plate's left end, clear of any glyph, is darker than the white
        # capture; outside the chip nothing changed.
        plate = image.pixelColor(round(rect.left()) + 2, round(rect.center().y()))
        assert plate.red() < 200
        assert image.pixelColor(round(rect.left()) - 4, round(rect.center().y())) == QColor(BACKGROUND)

    def test_a_corner_it_does_not_know_is_refused(self):
        with pytest.raises(ValueError):
            Watermark(corner="middle", opacity=70, text="acme")

    def test_an_opacity_outside_the_menus_range_is_refused(self):
        low, _high = WATERMARK["opacity_range"]

        with pytest.raises(ValueError):
            Watermark(corner="br", opacity=low - 1, text="acme")


class TestWatermarkTextStyle:
    """The text mark in the user's colour and font, with or without its
    plate. Painted onto a flat ground, and read back loosely: type is
    antialiased and its exact pixels are the rasteriser's."""

    AREA = QRectF(0, 0, 400, 300)

    def _paint(self, mark, ground=QColor(128, 128, 128)) -> QImage:
        image = QImage(400, 300, QImage.Format.Format_ARGB32)
        image.fill(ground)
        painter = QPainter(image)
        mark.paint(painter, self.AREA)
        painter.end()
        return image

    @staticmethod
    def _count(image: QImage, rect: QRectF, test) -> int:
        box = rect.toAlignedRect()
        return sum(
            1
            for x in range(box.left(), box.right() + 1)
            for y in range(box.top(), box.bottom() + 1)
            if test(image.pixelColor(x, y))
        )

    def test_the_text_is_in_the_chosen_colour(self):
        mark = Watermark(corner="br", opacity=100, text="ACME", color=QColor(255, 0, 0))
        image = self._paint(mark)

        reds = self._count(
            image, mark.rect(self.AREA),
            lambda c: c.red() > 200 and c.green() < 60 and c.blue() < 60,
        )

        assert reds > 10

    def test_by_default_it_is_the_plates_light_type(self):
        mark = Watermark(corner="br", opacity=100, text="ACME")
        image = self._paint(mark)

        reds = self._count(
            image, mark.rect(self.AREA),
            lambda c: c.red() > 200 and c.green() < 60 and c.blue() < 60,
        )
        light = self._count(image, mark.rect(self.AREA), lambda c: c.lightnessF() > 0.85)

        assert reds == 0
        assert light > 10

    def test_with_the_plate_off_the_ground_shows_round_the_type(self):
        ground = QColor(128, 128, 128)
        plated = Watermark(corner="br", opacity=100, text="ACME")
        bare = replace(plated, backing=False)

        with_plate = self._paint(plated, ground)
        without = self._paint(bare, ground)
        rect = bare.rect(self.AREA)
        # Just inside the chip's corner: plate there, bare ground without it.
        probe = (round(rect.left()) + 2, round(rect.top()) + 2)

        assert with_plate.pixelColor(*probe) != ground
        assert without.pixelColor(*probe) == ground

    @pytest.mark.parametrize(
        "ink,halo_is_dark",
        [(QColor(255, 255, 255), True), (QColor(20, 20, 20), False)],
    )
    def test_with_the_plate_off_a_halo_of_the_opposite_shade_edges_it(self, ink, halo_is_dark):
        ground = QColor(128, 128, 128)
        mark = Watermark(corner="br", opacity=100, text="ACME", color=ink, backing=False)
        image = self._paint(mark, ground)
        rect = mark.rect(self.AREA)

        if halo_is_dark:
            edged = self._count(image, rect, lambda c: c.lightness() < ground.lightness() - 25)
        else:
            edged = self._count(image, rect, lambda c: c.lightness() > ground.lightness() + 25)

        assert edged > 5

    def test_the_font_is_measured_as_it_is_painted(self):
        base = Watermark(corner="tl", opacity=100, text="Watermark Wm")
        families = QFontDatabase.families()
        if len(families) < 2:
            pytest.skip("one installed font family: nothing to measure against")
        widths = {}
        for family in families[:40]:
            styled = replace(base, font_family=family)
            widths[family] = styled.rect(QRectF(0, 0, 2000, 1000)).width()
        # Some installed family sets the same words to another width, so
        # the family really reaches the layout rather than only the paint.
        default = base.rect(QRectF(0, 0, 2000, 1000)).width()
        assert any(abs(width - default) > 1 for width in widths.values())

    def test_a_family_that_is_not_installed_still_lays_out(self):
        mark = Watermark(corner="br", opacity=100, text="ACME", font_family="No Such Family 9")

        assert mark.rect(self.AREA) is not None
        self._paint(mark)


class TestRenderSelectionWatermark:
    """#69: `render_selection` stamps the watermark once, above every mark."""

    MARK_CENTRE = (366, 276)  # of a 40x20 mark in a 400x300 capture's bottom right

    @staticmethod
    def _frame(image_size, logical_size) -> Frame:
        return Frame(
            image=make_image(size=image_size),
            logical_origin=QPointF(0, 0),
            logical_size=QSizeF(*logical_size),
        )

    def test_it_is_stamped_above_every_mark(self):
        frame = self._frame((400, 300), (400, 300))
        # A thick line straight through where the mark lands.
        line = Line(colour=BLUE, stroke_width=60, start=QPointF(300, 276), end=QPointF(400, 276))
        mark = Watermark(corner="br", opacity=100, image=solid_image(400, 200))

        exported = render_selection(frame, [line], QRectF(0, 0, 400, 300), watermark=mark)

        assert exported.pixelColor(*self.MARK_CENTRE) == MAGENTA
        assert exported.pixelColor(320, 276) == BLUE

    def test_without_one_nothing_is_stamped(self):
        frame = self._frame((400, 300), (400, 300))
        line = Line(colour=BLUE, stroke_width=6, start=QPointF(20, 20), end=QPointF(380, 280))
        selection = QRectF(0, 0, 400, 300)

        assert render_selection(frame, [line], selection, watermark=None) == render_selection(
            frame, [line], selection
        )

    def test_its_opacity_lets_the_capture_show_through(self):
        frame = self._frame((400, 300), (400, 300))
        mark = Watermark(corner="br", opacity=50, image=solid_image(400, 200))

        exported = render_selection(frame, [], QRectF(0, 0, 400, 300), watermark=mark)

        colour = exported.pixelColor(*self.MARK_CENTRE)
        assert (colour.red(), colour.blue()) == (255, 255)
        assert colour.green() == pytest.approx(128, abs=3)

    def test_it_sits_in_the_selections_corner_not_the_frames(self):
        frame = self._frame((600, 500), (600, 500))
        mark = Watermark(corner="tl", opacity=100, image=solid_image(400, 200))

        exported = render_selection(frame, [], QRectF(100, 150, 400, 300), watermark=mark)

        assert_edges_near(colour_bounds(exported, MAGENTA), QRect(14, 14, 40, 20))

    def test_a_scaled_export_stamps_it_where_the_screen_showed_it(self):
        # A 1.5x monitor: the frame holds one and a half pixels to a logical
        # one. The overlay paints in logical pixels on a device that makes
        # them physical; the export paints the crop's physical pixels.
        frame = self._frame((600, 450), (400, 300))
        mark = Watermark(corner="br", opacity=100, image=solid_image(400, 200))

        on_screen = make_image(size=(600, 450))
        on_screen.setDevicePixelRatio(1.5)
        painter = QPainter(on_screen)
        mark.paint(painter, QRectF(0, 0, 400, 300), 1.0, 1.5)
        painter.end()
        exported = render_selection(frame, [], QRectF(0, 0, 400, 300), watermark=mark)

        expected = QRect(519, 399, 60, 30)
        assert_edges_near(colour_bounds(on_screen, MAGENTA), expected)
        assert_edges_near(colour_bounds(exported, MAGENTA), expected)
