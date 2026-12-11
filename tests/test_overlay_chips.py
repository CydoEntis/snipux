"""The chips above the selection."""

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QMargins
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest

from snipux import platform
from snipux.overlay import OverlayWindow, chips, selectionframe, selectionpainting
from snipux.overlay.desk import Desk
from snipux.overlay.selectionframe import Handle

from overlay_support import _blend, _mark, make_frame, pixel, qapp


class TestDimensionChipText:
    """SNX-43: the dimension chip's text -- the selection's *logical* size,
    and the mark-count pluralisation rule ("1 mark" singular, "N marks"
    otherwise) -- per docs/design/overlay-redesign.md's "Chips above the
    selection".
    """

    def _overlay(self, size=(600, 600)):
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(100, 100, 300, 150))
        return overlay

    def test_reads_the_selection_size(self):
        overlay = self._overlay()

        size_text, _ = overlay.chips.dimension_texts()

        assert size_text == "300 × 150"

    def test_reads_logical_size_not_physical_pixels_under_scaling(self):
        # The image is 2x the logical size -- a devicePixelRatio-2 display
        # -- so a read of the frame's own pixel geometry (rather than the
        # window-local logical `selection.rect` this window already keeps, per
        # the class docstring) would double every number here.
        frame = make_frame(image_size=(1200, 800), logical_size=(600, 400))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(50, 50, 200, 120))

        size_text, _ = overlay.chips.dimension_texts()

        assert size_text == "200 × 120"

    def test_with_no_marks_there_is_no_count(self):
        overlay = self._overlay()

        _, mark_text = overlay.chips.dimension_texts()

        assert mark_text == ""

    def test_exactly_one_mark_reads_singular(self):
        overlay = self._overlay()
        overlay.ink.add(_mark())

        _, mark_text = overlay.chips.dimension_texts()

        assert mark_text == "1 mark"

    def test_two_marks_reads_plural(self):
        overlay = self._overlay()
        overlay.ink.add(_mark())
        overlay.ink.add(_mark())

        _, mark_text = overlay.chips.dimension_texts()

        assert mark_text == "2 marks"

    def test_undoing_back_to_one_mark_returns_to_singular(self):
        # The count is read fresh every call (see the method's own
        # docstring), so it has to follow the mark count back down, not
        # just up.
        overlay = self._overlay()
        overlay.ink.add(_mark())
        overlay.ink.add(_mark())

        overlay.ink.undo()

        _, mark_text = overlay.chips.dimension_texts()
        assert mark_text == "1 mark"


class TestDimensionChipLiveUpdate:
    """SNX-43 AC: 'the chip updates live while the selection is being
    resized.'
    """

    def test_text_reflects_the_in_progress_drag_before_release(self):
        frame = make_frame(image_size=(500, 500), logical_size=(500, 500))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(100, 100, 150, 100))
        before, _ = overlay.chips.dimension_texts()
        assert before == "150 × 100"
        press = overlay.selection.edge_handle_rect(Handle.RIGHT).center().toPoint()

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=press)
        QTest.mouseMove(overlay, QPoint(300, 150))  # still mid-drag, no release yet

        mid_drag, _ = overlay.chips.dimension_texts()
        assert mid_drag == "200 × 100"

        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(300, 150))


class TestDimensionChipGeometry:
    """SNX-43 AC: 'the dimension chip is left-aligned to the selection's
    left edge... above the selection's top edge.'
    """

    def _overlay(self, size=(600, 600)):
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(120, 200, 260, 140))
        return overlay

    def test_left_aligned_to_the_selections_left_edge(self):
        overlay = self._overlay()

        rect = overlay.chips.dimension_rect()

        assert rect.left() == pytest.approx(overlay.selection.rect.left())

    def test_sits_the_set_distance_above_the_selections_top_edge(self):
        overlay = self._overlay()

        rect = overlay.chips.dimension_rect()

        assert rect.top() == pytest.approx(
            overlay.selection.rect.top() - selectionframe.CHIP_ABOVE
        )

    def test_grows_to_fit_a_longer_mark_count_reading(self):
        overlay = self._overlay()
        narrow = overlay.chips.dimension_rect()
        for _ in range(20):
            overlay.ink.add(_mark())

        wide = overlay.chips.dimension_rect()

        assert wide.width() > narrow.width()
        # Still left-aligned to the same edge -- only the right edge grows.
        assert wide.left() == pytest.approx(narrow.left())


class TestFrozenPillGeometry:
    """SNX-43 AC: 'the Frozen pill is right-aligned to its right edge...
    above the selection's top edge.'
    """

    def _overlay(self, size=(600, 600)):
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(120, 200, 260, 140))
        return overlay

    def test_right_aligned_to_the_selections_right_edge(self):
        overlay = self._overlay()
        sel = QRectF(overlay.selection.rect)  # QRect.right() is inclusive; QRectF's isn't

        rect = overlay.chips.frozen_rect()

        assert rect.right() == pytest.approx(sel.right())

    def test_sits_the_set_distance_above_the_selections_top_edge(self):
        overlay = self._overlay()

        rect = overlay.chips.frozen_rect()

        assert rect.top() == pytest.approx(
            overlay.selection.rect.top() - selectionframe.CHIP_ABOVE
        )

    def test_sits_at_the_same_height_as_the_dimension_chip(self):
        overlay = self._overlay()

        assert overlay.chips.frozen_rect().top() == pytest.approx(
            overlay.chips.dimension_rect().top()
        )


class TestChipsPixels:
    """SNX-43: both chips actually paint their token-coloured fill."""

    def _overlay(self, size=(900, 900)):
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame)
        # Wide enough that the two chips -- one left-aligned to the
        # selection, one right-aligned -- never overlap regardless of which
        # mono/sans family design.font_families() falls back to when IBM
        # Plex isn't bundled (a wider fallback glyph could otherwise widen
        # the dimension chip enough to reach under the Frozen pill's own
        # sample point).
        overlay.set_selection(QRect(150, 200, 500, 120))
        return overlay

    def test_dimension_chip_paints_its_light_background(self):
        overlay = self._overlay()
        # In the padding, left of the text.
        rect = overlay.chips.dimension_rect()
        sample = QPoint(round(rect.left() + 3), round(rect.center().y()))

        rendered = overlay.grab().toImage()

        assert pixel(rendered, sample) == chips.LIGHT_BG

    def test_frozen_pill_paints_its_dark_background_at_the_token_alpha(self):
        overlay = self._overlay()
        rect = overlay.chips.frozen_rect()
        # Near the right edge, past where the pin icon/label are painted, so
        # this samples the plain fill rather than a glyph pixel.
        sample = QPoint(round(rect.right() - 3), round(rect.center().y()))

        rendered = overlay.grab().toImage()
        # The pill sits above the selection, i.e. over the *scrim*, not the
        # bare frame -- so the base this blends onto is itself already
        # DIM-blended, same as the scrim's own token colour/alpha.
        scrimmed = _blend(QColor(10, 20, 30), selectionpainting.DIM)
        expected = _blend(scrimmed, chips.DARK_BG)
        sampled = pixel(rendered, sample)

        assert sampled.red() == pytest.approx(expected.red(), abs=2)
        assert sampled.green() == pytest.approx(expected.green(), abs=2)
        assert sampled.blue() == pytest.approx(expected.blue(), abs=2)


class TestChipsExcludedFromExport:
    """SNX-43 AC: 'neither chip appears in the exported image.'"""

    def _overlay(self, size=(600, 600)):
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(150, 200, 200, 120))
        return overlay

    def test_rendered_image_size_matches_the_selection_not_the_chips(self):
        overlay = self._overlay()

        rendered = overlay.delivery.rendered_image()

        # Both chips sit outside the selection rect (above its top edge);
        # if either had leaked into the export, the flattened image would
        # be taller than the plain selection instead of exactly its size.
        assert (rendered.width(), rendered.height()) == (200, 120)

    def test_rendered_image_pixels_match_the_frames_own_colour(self):
        overlay = self._overlay()

        rendered = overlay.delivery.rendered_image()

        base = QColor(10, 20, 30)
        for x, y in [(0, 0), (199, 0), (0, 119), (199, 119), (100, 60)]:
            assert pixel(rendered, x, y) == base


class TestChipsStayOnTheSelectionsMonitor:
    """The size chip and the Frozen pill sat a fixed distance above the
    selection wherever that put them. A selection touching the top of its
    monitor -- Full screen always does -- drew them on the monitor above,
    in a gap between monitors, or off the desk; and on a narrow selection
    the two were drawn over each other.

    The desk is two monitors side by side with a third above them. Every
    rect is window-local logical, the space the chips are painted in.
    """

    # Absolute logical: the window's origin is the desk's top-left.
    LEFT = QRectF(0, 0, 2560, 1440)
    RIGHT = QRectF(2560, 0, 2560, 1440)
    ABOVE = QRectF(1219, -1440, 2560, 1440)
    ORIGIN = QPointF(0, -1440)

    @pytest.fixture(autouse=True)
    def _no_desktop_chrome(self, monkeypatch):
        monkeypatch.setattr(
            platform.current, "reserved_margins", lambda screen: QMargins()
        )

    def _overlay(self, absolute_selection: QRectF) -> OverlayWindow:
        # A small image stretched over the desk: only geometry is read here.
        frame = make_frame(
            image_size=(512, 288),
            logical_size=(5120, 2880),
            logical_origin=(self.ORIGIN.x(), self.ORIGIN.y()),
        )
        overlay = OverlayWindow(
            frame, monitor_geometries=[self.LEFT, self.RIGHT, self.ABOVE]
        )
        overlay.set_selection(absolute_selection.translated(-self.ORIGIN).toRect())
        return overlay

    def _chips(self, overlay):
        return overlay.chips.dimension_rect(), overlay.chips.frozen_rect()

    def _local(self, monitor: QRectF) -> QRectF:
        return monitor.translated(-self.ORIGIN)

    @pytest.mark.parametrize("monitor", [LEFT, RIGHT, ABOVE])
    def test_full_screen_keeps_both_chips_on_that_monitor(self, monitor):
        overlay = self._overlay(monitor)

        for chip in self._chips(overlay):
            assert self._local(monitor).contains(chip), chip

    def test_a_selection_under_the_gap_beside_the_upper_monitor_keeps_them(self):
        # Top-left of the left monitor: above it is no monitor at all.
        overlay = self._overlay(QRectF(100, 0, 800, 400))

        for chip in self._chips(overlay):
            assert self._local(self.LEFT).contains(chip), chip

    def test_with_room_above_they_sit_above_the_selection_as_before(self):
        overlay = self._overlay(QRectF(300, 500, 800, 400))
        selection = QRectF(overlay.selection.rect)

        chip, pill = self._chips(overlay)

        assert chip.topLeft() == QPointF(
            selection.left(), selection.top() - selectionframe.CHIP_ABOVE
        )
        assert pill.right() == pytest.approx(selection.right())
        assert pill.top() == pytest.approx(chip.top())

    def test_on_a_narrow_selection_they_do_not_overlap(self):
        overlay = self._overlay(QRectF(300, 500, 90, 400))

        chip, pill = self._chips(overlay)

        assert not chip.intersects(pill)
        assert chip.left() == pytest.approx(QRectF(overlay.selection.rect).left())

    def test_a_narrow_selection_at_the_desks_right_edge_keeps_both_on_it(self):
        overlay = self._overlay(QRectF(5020, 500, 90, 400))

        chip, pill = self._chips(overlay)

        assert not chip.intersects(pill)
        for rect in (chip, pill):
            assert self._local(self.RIGHT).contains(rect), rect

    def test_they_clear_what_the_desktop_reserves_along_the_top(self, monkeypatch):
        monkeypatch.setattr(
            Desk, "_reserved_margins", lambda _self, monitor: QMargins(0, 32, 0, 0)
        )
        overlay = self._overlay(self.LEFT)

        for chip in self._chips(overlay):
            assert chip.top() >= self._local(self.LEFT).top() + 32, chip
