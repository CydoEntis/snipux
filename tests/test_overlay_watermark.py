"""The watermark on the overlay."""

from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage
from PySide6.QtTest import QTest

from snipux import design
from snipux import setup_desktop
from snipux.design import tokens
from snipux.shapes import Line, Rectangle
from snipux.overlay import OverlayWindow, watermarking
from snipux.toolbar import FloatingBar
from snipux.watermark import WatermarkChoice, WatermarkMenu

from overlay_support import make_frame, pixel, qapp


# ---------------------------------------------------------------------------
# The watermark (#69)
# ---------------------------------------------------------------------------

WATERMARK_MAGENTA = QColor(255, 0, 255)


def _keep_watermark_image(tmp_path, size=(400, 200), data: bytes | None = None) -> None:
    """Settings' Image, kept the way Save keeps it, in this test's own config:
    a solid magenta picture of `size` pixels, or `data` as the file."""
    source = tmp_path / "pictures" / "logo.png"
    source.parent.mkdir(parents=True, exist_ok=True)
    if data is None:
        image = QImage(*size, QImage.Format.Format_ARGB32)
        image.fill(WATERMARK_MAGENTA)
        assert image.save(str(source))
    else:
        source.write_bytes(data)
    assert setup_desktop.save_watermark_image(source)
    setup_desktop.save_watermark_kind("image")


def _switch_watermark_on(corner: str = "br", opacity: int = 100) -> None:
    """What a user leaves behind on an earlier snip this session."""
    session = watermarking.watermark_session
    session.enabled, session.corner, session.opacity = True, corner, opacity


def _exact_bounds(image: QImage, colour: QColor, region: QRect | None = None) -> QRect:
    """The smallest rect holding every pixel exactly `colour` -- a solid mark's
    extent, less whatever its edges blended -- in `image`'s own pixels."""
    region = region if region is not None else image.rect()
    target = colour.rgb()
    xs, ys = [], []
    for y in range(region.top(), region.bottom() + 1):
        for x in range(region.left(), region.right() + 1):
            if image.pixel(x, y) == target:
                xs.append(x)
                ys.append(y)
    if not xs:
        return QRect()
    return QRect(min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)


def _physical(logical: QRectF, ratio: float, origin: QPointF = QPointF(0, 0)) -> QRect:
    """`logical`, less `origin`, in pixels `ratio` to a logical pixel."""
    return QRect(
        round((logical.x() - origin.x()) * ratio),
        round((logical.y() - origin.y()) * ratio),
        round(logical.width() * ratio),
        round(logical.height() * ratio),
    )


def _assert_edges_near(found: QRect, expected: QRect, tolerance: int = 1) -> None:
    assert not found.isNull(), f"no mark found where {expected} was expected"
    for edge in ("left", "top", "right", "bottom"):
        assert abs(getattr(found, edge)() - getattr(expected, edge)()) <= tolerance, (
            edge, found, expected
        )


class TestWatermarkSlot:
    """The watermark is a toggle beside the style dot, with a notch -- not a
    tool: docs/design/bars/README.md, "Watermark is not a tool"."""

    @staticmethod
    def _bar(**kwargs) -> FloatingBar:
        bar = FloatingBar(**kwargs)
        bar.resize(bar.sizeHint())
        bar.show()
        QTest.qWaitForWindowExposed(bar)
        return bar

    def test_it_sits_after_the_style_dot_with_the_layers_glyph(self):
        bar = self._bar()

        assert bar._watermark._icon_name == tokens.WATERMARK["glyph"] == "layers"
        assert (
            bar._style_dot.geometry().right()
            < bar._watermark.geometry().left()
            < bar._undo_button.geometry().left()
        )

    def test_its_notch_says_what_it_opens(self):
        assert FloatingBar()._watermark.notch.toolTip() == "Watermark options"

    def test_pressing_it_asks_for_the_toggle_and_arms_no_tool(self):
        bar = self._bar()
        bar.select_tool("pen")
        toggled = Mock()
        bar.watermarkToggled.connect(toggled)

        QTest.mouseClick(bar._watermark, Qt.MouseButton.LeftButton)

        toggled.assert_called_once()
        assert bar.active_tool == "pen"
        assert not bar._watermark.is_active

    def test_its_notch_asks_for_the_menu_and_toggles_nothing(self):
        bar = self._bar()
        toggled, opened = Mock(), Mock()
        bar.watermarkToggled.connect(toggled)
        bar.watermarkMenuRequested.connect(opened)

        QTest.mouseClick(bar._watermark.notch, Qt.MouseButton.LeftButton)

        opened.assert_called_once()
        toggled.assert_not_called()

    def test_its_tooltip_says_whether_it_is_on(self):
        bar = FloatingBar()
        assert bar._watermark.toolTip() == "Watermark is off"

        bar.set_watermark_on(True)

        assert bar._watermark.toolTip() == "Watermark is on — applied on export"

    def test_on_it_wears_the_accent_wash_not_an_armed_tools_white(self):
        bar = FloatingBar()

        bar.set_watermark_on(True)

        background, glyph = bar._watermark._colours(hovered=False)
        assert background == design.watermark_color("ON_BG")
        assert glyph == design.watermark_color("ON_FG")
        assert background != design.bar_color("TOOL_ACTIVE_BG")

    def test_greyed_it_says_why_and_neither_it_nor_its_notch_does_anything(self):
        bar = self._bar()
        bar.set_watermark_unavailable(tokens.WATERMARK_UNSET)
        toggled, opened = Mock(), Mock()
        bar.watermarkToggled.connect(toggled)
        bar.watermarkMenuRequested.connect(opened)

        QTest.mouseClick(bar._watermark, Qt.MouseButton.LeftButton)
        QTest.mouseClick(bar._watermark.notch, Qt.MouseButton.LeftButton)

        toggled.assert_not_called()
        opened.assert_not_called()
        assert bar._watermark.isVisible(), "greyed, not hidden"
        assert bar._watermark.toolTip() == tokens.WATERMARK_UNSET
        assert bar._watermark._colours(hovered=True) == (None, design.bar_color("TOOL_DISABLED_FG"))

    def test_the_review_windows_bar_has_none(self):
        # The snip it opens was already exported by the overlay, watermark
        # and all -- see FloatingBar.__init__.
        assert FloatingBar(trailing="crop")._watermark.isHidden()


class TestWatermarkMenuComposition:
    """The watermark slot's menu, per the spec's markup: four corners, an
    opacity slider, and a note that the mark itself is Settings'."""

    def test_its_width_is_the_whole_menu_border_included(self):
        menu = WatermarkMenu()
        menu.resize(menu.sizeHint())

        assert menu.grab().deviceIndependentSize().width() == tokens.WatermarkMetric.MENU_W == 238

    def test_it_offers_the_four_corners_with_bottom_right_chosen(self):
        menu = WatermarkMenu()

        assert list(menu._corner_buttons) == ["tl", "tr", "bl", "br"]
        assert [button.toolTip() for button in menu._corner_buttons.values()] == [
            "Top left", "Top right", "Bottom left", "Bottom right"
        ]
        assert menu.corner == "br"
        assert [c for c, button in menu._corner_buttons.items() if button.is_selected] == ["br"]

    def test_opacity_runs_from_twenty_to_a_hundred_and_starts_at_seventy(self):
        menu = WatermarkMenu()

        assert (menu._slider.minimum(), menu._slider.maximum()) == (20, 100)
        assert menu.opacity == 70
        assert menu._readout.text() == "70%"

    def test_picking_a_corner_reports_it_and_the_menu_stays_open(self):
        menu = WatermarkMenu()
        menu.show()
        picked = Mock()
        menu.cornerPicked.connect(picked)

        QTest.mouseClick(menu._corner_buttons["tl"], Qt.MouseButton.LeftButton)

        picked.assert_called_once_with("tl")
        assert menu.corner == "tl"
        assert menu.isVisible()

    def test_moving_the_slider_reports_the_opacity_and_reads_it_out(self):
        menu = WatermarkMenu()
        changed = Mock()
        menu.opacityChanged.connect(changed)

        menu._slider.setValue(40)

        changed.assert_called_once_with(40)
        assert menu._readout.text() == "40%"

    def test_seeding_it_reports_nothing(self):
        menu = WatermarkMenu()
        picked, changed = Mock(), Mock()
        menu.cornerPicked.connect(picked)
        menu.opacityChanged.connect(changed)

        menu.set_corner("tr")
        menu.set_opacity(55)

        picked.assert_not_called()
        changed.assert_not_called()
        assert menu._readout.text() == "55%"

    def test_the_note_says_where_the_mark_itself_is_set(self):
        menu = WatermarkMenu()

        assert menu._note.text() == tokens.WATERMARK_MENU_NOTE
        assert "Settings" in menu._note.text()

    def test_its_wrapped_note_is_not_clipped(self):
        menu = WatermarkMenu()
        menu.resize(menu.sizeHint())
        menu.show()
        QTest.qWaitForWindowExposed(menu)

        note = menu._note
        assert note.height() >= note.heightForWidth(note.width())
        assert note.geometry().bottom() < menu.height()


class TestWatermarkOverlayIntegration:
    """The watermark slot and its menu, wired into `OverlayWindow`."""

    SELECTION = QRect(400, 200, 400, 300)

    def _overlay(self, selection=None) -> OverlayWindow:
        frame = make_frame(image_size=(1600, 1000), logical_size=(1600, 1000))
        overlay = OverlayWindow(frame)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(selection or self.SELECTION)
        return overlay

    @staticmethod
    def _notch(overlay):
        """A right click on the toggle, which opens its menu or closes it."""
        QTest.mouseClick(overlay.bar.watermark_button, Qt.MouseButton.RightButton)
        return overlay.watermark.menu

    def test_with_nothing_in_settings_the_slot_is_greyed_with_why(self):
        overlay = self._overlay()
        slot = overlay.bar.watermark_button

        QTest.mouseClick(slot, Qt.MouseButton.LeftButton)
        self._notch(overlay)

        assert slot.isVisible() and not slot.isEnabled()
        assert slot.tip_text == tokens.WATERMARK_UNSET
        assert not watermarking.watermark_session.enabled
        assert not overlay.watermark.menu.isVisible()
        assert overlay.watermark.mark() is None

    def test_image_chosen_with_none_kept_is_greyed_as_unset(self):
        setup_desktop.save_watermark_kind("image")
        setup_desktop.save_watermark_text("acme")

        overlay = self._overlay()

        assert overlay.bar.watermark_button.tip_text == tokens.WATERMARK_UNSET

    def test_a_kept_image_that_went_missing_greys_it_with_that_reason(self, tmp_path):
        _keep_watermark_image(tmp_path)
        setup_desktop.load_watermark_image().unlink()

        overlay = self._overlay()

        assert overlay.bar.watermark_button.tip_text == tokens.WATERMARK_IMAGE_MISSING

    def test_a_kept_image_that_cannot_be_read_greys_it_with_that_reason(self, tmp_path):
        _keep_watermark_image(tmp_path, data=b"not a picture at all")

        overlay = self._overlay()

        assert overlay.bar.watermark_button.tip_text == tokens.WATERMARK_IMAGE_UNREADABLE

    def test_a_greyed_slot_never_stops_the_capture(self, tmp_path):
        _keep_watermark_image(tmp_path, data=b"not a picture at all")
        _switch_watermark_on()
        overlay = self._overlay()

        exported = overlay.delivery.rendered_image()

        assert exported.size() == self.SELECTION.size()

    def test_text_in_settings_makes_it_live(self):
        setup_desktop.save_watermark_text("acme · internal")
        overlay = self._overlay()

        QTest.mouseClick(overlay.bar.watermark_button, Qt.MouseButton.LeftButton)

        assert overlay.bar.watermark_button.is_on
        assert overlay.bar.watermark_button.tip_text == tokens.WATERMARK_TOOLTIP_ON
        assert overlay.watermark.mark().text == "acme · internal"

    def test_pressing_it_again_switches_it_off(self):
        setup_desktop.save_watermark_text("acme")
        overlay = self._overlay()
        QTest.mouseClick(overlay.bar.watermark_button, Qt.MouseButton.LeftButton)

        QTest.mouseClick(overlay.bar.watermark_button, Qt.MouseButton.LeftButton)

        assert not overlay.bar.watermark_button.is_on
        assert overlay.watermark.mark() is None

    def test_the_notch_opens_its_menu_and_again_closes_it(self):
        setup_desktop.save_watermark_text("acme")
        overlay = self._overlay()

        assert self._notch(overlay).isVisible()
        assert not self._notch(overlay).isVisible()

    def test_it_opens_above_the_rail(self):
        setup_desktop.save_watermark_text("acme")
        overlay = self._overlay()

        menu = self._notch(overlay)

        assert menu.geometry().bottom() < overlay.bar.geometry().top()
        assert overlay.placement.bounds().contains(QRectF(menu.geometry()))

    def test_it_opens_below_a_rail_that_sits_above_the_selection(self):
        setup_desktop.save_watermark_text("acme")
        overlay = self._overlay(selection=QRect(400, 100, 400, 890))
        assert overlay.bar.side == "above"

        menu = self._notch(overlay)

        assert menu.geometry().top() > overlay.bar.geometry().bottom()
        assert overlay.placement.bounds().contains(QRectF(menu.geometry()))

    def test_a_press_on_the_toggles_corner_opens_the_menu_without_switching_it(self):
        setup_desktop.save_watermark_text("acme")
        overlay = self._overlay()
        button = overlay.bar.watermark_button

        QTest.mouseClick(
            button, Qt.MouseButton.LeftButton,
            pos=QPoint(button.width() - 4, button.height() - 4),
        )

        assert overlay.watermark.menu.isVisible()
        assert not button.is_on

    def test_one_menu_is_open_at_a_time(self):
        setup_desktop.save_watermark_text("acme")
        overlay = self._overlay()
        overlay.bar.select_tool("rect")
        menu = self._notch(overlay)

        overlay.bar.button("shapes").click()
        assert overlay.menus.families["shapes"].isVisible()
        assert not menu.isVisible()

        self._notch(overlay)
        assert menu.isVisible()
        assert not overlay.menus.families["shapes"].isVisible()

    def test_opening_it_closes_the_style_popover(self):
        setup_desktop.save_watermark_text("acme")
        overlay = self._overlay()
        QTest.mouseClick(overlay.bar._tool_buttons["pen"], Qt.MouseButton.LeftButton)
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)
        assert overlay.tools.popup.isVisible()

        menu = self._notch(overlay)

        assert menu.isVisible()
        assert not overlay.tools.popup.isVisible()

    def test_opening_the_style_popover_closes_it(self):
        setup_desktop.save_watermark_text("acme")
        overlay = self._overlay()
        QTest.mouseClick(overlay.bar._tool_buttons["pen"], Qt.MouseButton.LeftButton)
        menu = self._notch(overlay)

        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)

        assert overlay.tools.popup.isVisible()
        assert not menu.isVisible()

    def test_switching_it_closes_an_open_menu(self):
        setup_desktop.save_watermark_text("acme")
        overlay = self._overlay()
        overlay.bar.select_tool("blur")
        overlay.bar.button("redact").click()
        assert overlay.menus.families["redact"].isVisible()

        QTest.mouseClick(overlay.bar.watermark_button, Qt.MouseButton.LeftButton)

        assert not overlay.menus.families["redact"].isVisible()

    def test_a_press_outside_closes_it_and_does_nothing_else(self):
        setup_desktop.save_watermark_text("acme")
        overlay = self._overlay()
        menu = self._notch(overlay)

        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))

        assert not menu.isVisible()
        assert overlay.selection.rect == self.SELECTION

    def test_a_press_on_it_stays_in_it(self):
        setup_desktop.save_watermark_text("acme")
        overlay = self._overlay()
        menu = self._notch(overlay)

        QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=QPoint(4, 4))

        assert menu.isVisible()
        assert overlay.selection.rect == self.SELECTION

    def test_esc_closes_it_and_nothing_else(self):
        setup_desktop.save_watermark_text("acme")
        overlay = self._overlay()
        overlay.ink.add(
            Rectangle(
                colour=QColor(255, 0, 0), stroke_width=4,
                start=QPointF(450, 250), end=QPointF(500, 300),
            )
        )
        menu = self._notch(overlay)

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert not menu.isVisible()
        assert len(overlay.ink.marks) == 1
        assert overlay.selection.rect == self.SELECTION

    def test_its_corner_and_opacity_move_the_mark(self):
        setup_desktop.save_watermark_text("acme")
        overlay = self._overlay()
        QTest.mouseClick(overlay.bar.watermark_button, Qt.MouseButton.LeftButton)
        menu = self._notch(overlay)

        QTest.mouseClick(menu._corner_buttons["tl"], Qt.MouseButton.LeftButton)
        menu._slider.setValue(35)

        mark = overlay.watermark.mark()
        assert (mark.corner, mark.opacity) == ("tl", 35)
        assert menu.isVisible()

    def test_it_hides_with_the_overlay_and_with_the_selection(self):
        setup_desktop.save_watermark_text("acme")
        overlay = self._overlay()
        menu = self._notch(overlay)

        overlay.set_selection(None)
        assert not menu.isVisible()

        overlay.set_selection(self.SELECTION)
        self._notch(overlay)
        overlay.hide()
        assert not menu.isVisible()


class TestWatermarkPreview:
    """While it is on, the mark previews inside the selection, at the corner
    and opacity the menu set."""

    SELECTION = QRect(400, 200, 400, 300)

    def _grab(self, tmp_path, corner: str) -> tuple[QImage, float]:
        _keep_watermark_image(tmp_path)
        _switch_watermark_on(corner)
        frame = make_frame(image_size=(1600, 1000), logical_size=(1600, 1000))
        # Never shown, so no chrome is laid over what is sampled.
        overlay = OverlayWindow(frame)
        overlay.set_selection(self.SELECTION)
        image = overlay.grab().toImage()
        return image, image.devicePixelRatio()

    @pytest.mark.parametrize(
        "corner,left,top",
        [
            # A 400x300 selection: 5% of its shorter side is under the floor,
            # so the 2:1 image is a 40x20 mark, 14 in from its corner.
            ("tl", 400 + 14, 200 + 14),
            ("tr", 800 - 14 - 40, 200 + 14),
            ("bl", 400 + 14, 500 - 14 - 20),
            ("br", 800 - 14 - 40, 500 - 14 - 20),
        ],
    )
    def test_it_previews_in_the_selections_corner(self, tmp_path, corner, left, top):
        image, ratio = self._grab(tmp_path, corner)

        found = _exact_bounds(image, WATERMARK_MAGENTA, _physical(QRectF(self.SELECTION), ratio))

        _assert_edges_near(found, _physical(QRectF(left, top, 40, 20), ratio))

    def test_it_previews_at_its_opacity(self, tmp_path):
        _keep_watermark_image(tmp_path)
        _switch_watermark_on("br", opacity=50)
        frame = make_frame(image_size=(1600, 1000), logical_size=(1600, 1000))
        overlay = OverlayWindow(frame)
        overlay.set_selection(self.SELECTION)

        colour = pixel(overlay.grab().toImage(), 800 - 14 - 20, 500 - 14 - 10)

        assert colour.red() == pytest.approx((10 + 255) / 2, abs=3)
        assert colour.green() == pytest.approx(20 / 2, abs=3)

    def test_nothing_previews_while_it_is_off(self, tmp_path):
        _keep_watermark_image(tmp_path)
        frame = make_frame(image_size=(1600, 1000), logical_size=(1600, 1000))
        overlay = OverlayWindow(frame)
        overlay.set_selection(self.SELECTION)

        assert _exact_bounds(overlay.grab().toImage(), WATERMARK_MAGENTA).isNull()

    def test_nothing_previews_while_a_recording_is_framed(self, tmp_path):
        _keep_watermark_image(tmp_path)
        _switch_watermark_on()
        frame = make_frame(image_size=(1600, 1000), logical_size=(1600, 1000))
        overlay = OverlayWindow(frame)
        overlay.chooser.set_kind("record")
        overlay.set_selection(self.SELECTION)

        assert _exact_bounds(overlay.grab().toImage(), WATERMARK_MAGENTA).isNull()


class TestWatermarkExport:
    """The export carries the mark exactly where the preview put it.

    Runs at whatever scale the suite does -- it is kept green at
    QT_SCALE_FACTOR=1 and 1.5 -- over a frame the size a capture at that
    scale really is, as `TestExportedStrokeWidth` does. The inset and the
    mark's size are logical pixels; the preview is read in the window's
    physical pixels and the export in the crop's, and both must show the
    same mark: not one two-thirds the size of the other.
    """

    LOGICAL = (400, 300)
    SELECTION = QRect(40, 60, 320, 200)

    def _overlay(self, tmp_path, corner: str) -> tuple[OverlayWindow, float]:
        ratio = QGuiApplication.primaryScreen().devicePixelRatio()
        _keep_watermark_image(tmp_path)
        _switch_watermark_on(corner)
        width, height = self.LOGICAL
        frame = make_frame(
            image_size=(round(width * ratio), round(height * ratio)),
            logical_size=self.LOGICAL,
        )
        overlay = OverlayWindow(frame)
        overlay.set_selection(self.SELECTION)
        return overlay, ratio

    @pytest.mark.parametrize(
        "corner,left,top",
        [
            # A 320x200 selection gives a 40x20 mark, 14 in.
            ("tl", 40 + 14, 60 + 14),
            ("tr", 360 - 14 - 40, 60 + 14),
            ("bl", 40 + 14, 260 - 14 - 20),
            ("br", 360 - 14 - 40, 260 - 14 - 20),
        ],
    )
    def test_the_export_carries_the_mark_where_the_preview_put_it(self, tmp_path, corner, left, top):
        overlay, ratio = self._overlay(tmp_path, corner)
        logical = QRectF(left, top, 40, 20)

        on_screen = overlay.grab().toImage()
        exported = overlay.delivery.rendered_image()

        seen = _exact_bounds(on_screen, WATERMARK_MAGENTA)
        saved = _exact_bounds(exported, WATERMARK_MAGENTA)
        assert on_screen.devicePixelRatio() == ratio  # the grab really is physical
        _assert_edges_near(seen, _physical(logical, ratio))
        _assert_edges_near(saved, _physical(logical, ratio, QPointF(self.SELECTION.topLeft())))
        assert abs(saved.width() - seen.width()) <= 1
        assert abs(saved.height() - seen.height()) <= 1

    def test_nothing_is_stamped_while_it_is_off(self, tmp_path):
        overlay, _ratio = self._overlay(tmp_path, "br")
        watermarking.watermark_session.enabled = False

        assert _exact_bounds(overlay.delivery.rendered_image(), WATERMARK_MAGENTA).isNull()


class TestWatermarkTextStyleInOverlay:
    """The colour, font and plate Settings keeps reach the mark the preview
    shows and the one the export stamps, read at the start of the snip."""

    SELECTION = QRect(40, 60, 320, 200)

    def _overlay(self) -> OverlayWindow:
        setup_desktop.save_watermark_kind("text")
        setup_desktop.save_watermark_text("ACME")
        setup_desktop.save_watermark_color("#ff00ff")
        setup_desktop.save_watermark_font("Georgia")
        setup_desktop.save_watermark_backing(False)
        _switch_watermark_on("br")
        overlay = OverlayWindow(make_frame(image_size=(400, 300), logical_size=(400, 300)))
        overlay.set_selection(self.SELECTION)
        return overlay

    def test_the_mark_carries_the_kept_style(self):
        mark = self._overlay().watermark.mark()

        assert mark.color == QColor("#ff00ff")
        assert mark.font_family == "Georgia"
        assert mark.backing is False

    def test_the_export_is_stamped_in_that_colour(self):
        overlay = self._overlay()
        exported = overlay.delivery.rendered_image()

        magentaish = sum(
            1
            for x in range(exported.width())
            for y in range(exported.height())
            if (c := exported.pixelColor(x, y)).red() > 200 and c.blue() > 200 and c.green() < 80
        )
        assert magentaish > 10

    def test_a_change_in_settings_reaches_the_next_snip(self):
        self._overlay()
        setup_desktop.save_watermark_color("#00ff00")

        after = OverlayWindow(make_frame(image_size=(400, 300), logical_size=(400, 300)))
        after.set_selection(self.SELECTION)

        assert after.watermark.mark().color == QColor("#00ff00")


class TestWatermarkIsNotAMark:
    """Applied once, on export, above every annotation -- never a mark in the
    undo stack, and out of the eraser's reach."""

    SELECTION = QRect(0, 0, 400, 300)
    MARK_CENTRE = QPointF(366, 276)  # of a 40x20 mark in a 400x300 selection's bottom right

    def _overlay(self, tmp_path) -> OverlayWindow:
        _keep_watermark_image(tmp_path)
        _switch_watermark_on("br")
        overlay = OverlayWindow(make_frame(image_size=(400, 300), logical_size=(400, 300)))
        overlay.set_selection(self.SELECTION)
        return overlay

    def _stamped(self, overlay) -> bool:
        return overlay.delivery.rendered_image().pixelColor(366, 276) == WATERMARK_MAGENTA

    def test_switching_it_on_leaves_nothing_to_undo(self):
        setup_desktop.save_watermark_text("acme")
        overlay = OverlayWindow(make_frame(image_size=(1600, 1000), logical_size=(1600, 1000)))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(400, 200, 400, 300))

        QTest.mouseClick(overlay.bar.watermark_button, Qt.MouseButton.LeftButton)

        assert overlay.bar.watermark_button.is_on
        assert overlay.ink.marks == ()
        assert not overlay.ink.can_undo
        assert not overlay.bar.undo_button.isEnabled()

    def test_undo_and_clear_leave_it_on_the_export(self, tmp_path):
        overlay = self._overlay(tmp_path)
        line = Line(
            colour=QColor(0, 0, 255), stroke_width=6,
            start=QPointF(20, 20), end=QPointF(200, 200),
        )

        overlay.ink.add(line)
        overlay.ink.undo()
        assert self._stamped(overlay)
        assert not overlay.ink.can_undo

        overlay.ink.add(line)
        overlay.ink.clear()
        assert self._stamped(overlay)
        overlay.ink.undo()
        assert overlay.ink.marks == (line,)
        assert self._stamped(overlay)

    def test_it_is_stamped_above_every_annotation(self, tmp_path):
        overlay = self._overlay(tmp_path)
        blue = QColor(0, 0, 255)

        overlay.ink.add(
            Line(colour=blue, stroke_width=60, start=QPointF(300, 276), end=QPointF(400, 276))
        )

        exported = overlay.delivery.rendered_image()
        assert exported.pixelColor(366, 276) == WATERMARK_MAGENTA
        assert exported.pixelColor(320, 276) == blue

    def test_the_eraser_cannot_take_it(self, tmp_path):
        overlay = self._overlay(tmp_path)

        assert overlay.ink.erase_at(self.MARK_CENTRE) is None

        assert overlay.ink.marks == ()
        assert self._stamped(overlay)


class TestWatermarkCarriesAcrossSnips:
    """The toggle, corner and opacity last the session; the content comes
    from Settings, fresh for every snip."""

    SELECTION = QRect(400, 200, 400, 300)

    def _overlay(self) -> OverlayWindow:
        overlay = OverlayWindow(make_frame(image_size=(1600, 1000), logical_size=(1600, 1000)))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(self.SELECTION)
        return overlay

    def test_a_fresh_session_starts_off_in_the_bottom_right_at_seventy(self):
        choice = WatermarkChoice()

        assert (choice.enabled, choice.corner, choice.opacity) == (False, "br", 70)

    def test_on_corner_and_opacity_carry_to_the_next_snip(self):
        setup_desktop.save_watermark_text("acme")
        first = self._overlay()
        QTest.mouseClick(first.bar.watermark_button, Qt.MouseButton.LeftButton)
        QTest.mouseClick(first.bar.watermark_button, Qt.MouseButton.RightButton)
        QTest.mouseClick(first.watermark.menu._corner_buttons["tl"], Qt.MouseButton.LeftButton)
        first.watermark.menu._slider.setValue(40)
        first.close()

        second = self._overlay()

        assert second.bar.watermark_button.is_on
        mark = second.watermark.mark()
        assert (mark.corner, mark.opacity) == ("tl", 40)
        assert (second.watermark.menu.corner, second.watermark.menu.opacity) == ("tl", 40)

    def test_the_content_is_read_fresh_for_each_snip(self):
        setup_desktop.save_watermark_text("first")
        _switch_watermark_on()
        first = self._overlay()
        first.close()

        setup_desktop.save_watermark_text("second")
        second = self._overlay()

        assert second.watermark.mark().text == "second"

    def test_content_removed_in_settings_greys_the_next_snip_without_losing_the_toggle(self):
        setup_desktop.save_watermark_text("acme")
        _switch_watermark_on()
        setup_desktop.save_watermark_text("")

        overlay = self._overlay()

        assert overlay.bar.watermark_button.tip_text == tokens.WATERMARK_UNSET
        assert not overlay.bar.watermark_button.is_on
        assert watermarking.watermark_session.enabled
