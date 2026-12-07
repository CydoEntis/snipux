"""The style dot, its popover and the keys that do the same."""

from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QColorDialog, QLineEdit, QWidget

from snipux import setup_desktop
from snipux.design import tokens
from snipux.shapes import Ellipse
from snipux.marks import ToolStyle, ToolStyles, session_styles
from snipux.overlay import OverlayWindow
from snipux.popovers import StylePopover, _CycleButton, _SwatchButton
from snipux.toolbar import FloatingBar

from overlay_support import _styled_overlay, make_frame, pixel, qapp


def _close_to(colour: QColor, hex_colour: str, tolerance: int = 10) -> bool:
    """Within `tolerance` of `hex_colour` on every channel -- for a pixel an
    antialiased edge may have nudged.
    """
    target = QColor(hex_colour)
    return all(
        abs(a - b) <= tolerance
        for a, b in zip(colour.getRgb()[:3], target.getRgb()[:3])
    )


class TestStyleDot:
    """#68: the style dot is its own preview -- a dot in the active tool's
    colour at its stroke's diameter, a ring for a shape that is outline
    only, dimmed for a tool with nothing to style -- and it opens the style
    popover.
    """

    RED = "#ef4444"

    @staticmethod
    def _dot_pixel(bar: FloatingBar, dx: float = 0.0) -> QColor:
        """A pixel `dx` right of the dot's centre, as the bar draws it.
        Grabbed through the bar, not the dot alone: a grab of the bare dot
        has no alpha channel, so a dimmed dot would read as fully opaque.
        """
        bar.resize(bar.sizeHint())
        image = bar.grab().toImage()
        centre = QRectF(bar._style_dot.geometry()).center()
        return pixel(image, centre.x() + dx, centre.y())

    def test_it_is_a_dot_in_the_tools_colour_at_its_stroke(self):
        bar = FloatingBar()
        bar.select_tool("pen")
        bar.set_style_preview(ToolStyle(colour=self.RED, size=10))

        centre = self._dot_pixel(bar)
        inside = self._dot_pixel(bar, 6)
        outside = self._dot_pixel(bar, 11)

        assert (centre.red(), centre.green(), centre.blue(), centre.alpha()) == (
            0xEF, 0x44, 0x44, 255
        )
        # 10px at the spec's scale is a 16px dot: 6px out is still the ink,
        # 11px out is past it and its ring.
        assert bar._style_dot.diameter == 10 * tokens.BarMetric.STYLE_DOT_SCALE
        assert _close_to(inside, self.RED)
        assert not _close_to(outside, self.RED, tolerance=60)

    def test_a_shape_that_is_outline_only_is_a_ring(self):
        bar = FloatingBar()
        bar.select_tool("rect")
        bar.set_style_preview(ToolStyle(colour=self.RED, size=10, fill="outline"))

        # A 16px dot with a 2px ring inside its edge: 6 to 8px out is the
        # ring, the centre is the button showing through. The ring is looked
        # for across its width rather than at one pixel: at a fractional scale
        # the dot's centre can fall between physical pixels, and which side it
        # rounds to follows the bar's width -- so the UI font -- which put a
        # single sample on the ring's antialiased edge in DejaVu Sans at 1.5x.
        red = QColor(self.RED)
        ring = min(
            (self._dot_pixel(bar, dx) for dx in (6.5, 7.0, 7.5)),
            key=lambda c: sum(abs(a - b) for a, b in zip(c.getRgb()[:3], red.getRgb()[:3])),
        )
        hole = self._dot_pixel(bar)

        assert bar._style_dot.is_ring
        assert _close_to(ring, self.RED)
        assert not _close_to(hole, self.RED, tolerance=60)

    @pytest.mark.parametrize("fill", ["filled", "both"])
    def test_a_shape_with_any_fill_is_a_dot(self, fill):
        bar = FloatingBar()
        bar.select_tool("ellipse")
        bar.set_style_preview(ToolStyle(colour=self.RED, size=10, fill=fill))

        assert not bar._style_dot.is_ring
        assert _close_to(self._dot_pixel(bar), self.RED)

    def test_a_tool_with_no_fill_is_never_a_ring(self):
        # A line remembers "outline" like every tool, but a ring would say
        # something about it that is not true.
        bar = FloatingBar()
        bar.select_tool("line")
        bar.set_style_preview(ToolStyle(colour=self.RED, size=10, fill="outline"))

        assert not bar._style_dot.is_ring
        assert _close_to(self._dot_pixel(bar), self.RED)

    def test_it_dims_for_a_tool_with_nothing_to_style(self):
        bar = FloatingBar()
        bar.set_style_preview(ToolStyle(colour=self.RED, size=10))
        bar.select_tool("pen")
        lit = self._dot_pixel(bar)

        bar.select_tool("eraser")
        dimmed = self._dot_pixel(bar)

        # At a third of its opacity the dot mostly shows the bar's dark glass
        # through it, so its red falls well short of the ink's.
        assert dimmed.red() < lit.red() - 60

    def test_its_tooltip_reads_the_colour_and_stroke(self):
        bar = FloatingBar()
        bar.select_tool("pen")
        bar.set_style_preview(ToolStyle(colour=self.RED, size=7))

        assert bar._style_dot.toolTip() == f"Pen · {self.RED} · 7px — click for style"

    def test_a_redactions_tooltip_reads_its_strength(self):
        bar = FloatingBar()
        bar.select_tool("pixelate")
        bar.set_style_preview(ToolStyle(colour=self.RED, size=7, strength=12))

        assert bar._style_dot.toolTip() == "Pixelate · strength 12 — click for style"

    def test_it_will_not_open_for_a_tool_with_nothing_to_style(self):
        overlay = _styled_overlay()
        QTest.mouseClick(overlay.bar._tool_buttons["eraser"], Qt.MouseButton.LeftButton)
        dot = overlay.bar._style_dot

        QTest.mouseClick(dot, Qt.MouseButton.LeftButton)

        assert overlay.tools.style_popover.isHidden()
        assert not dot.is_open
        assert dot.toolTip() == "Eraser has nothing to style"

    def test_blackout_has_nothing_to_style_either(self):
        bar = FloatingBar()

        bar.select_tool("blackout")

        assert not bar._style_dot.is_stylable
        assert bar._style_dot.toolTip() == "Blackout has nothing to style"

    def test_it_opens_the_popover_and_closes_it_again(self):
        overlay = _styled_overlay()
        QTest.mouseClick(overlay.bar._tool_buttons["redact"], Qt.MouseButton.LeftButton)
        dot = overlay.bar._style_dot

        QTest.mouseClick(dot, Qt.MouseButton.LeftButton)
        assert overlay.tools.style_popover.isVisible()
        assert dot.is_open

        QTest.mouseClick(dot, Qt.MouseButton.LeftButton)
        assert not overlay.tools.style_popover.isVisible()
        assert not dot.is_open
        assert overlay.tool_hint.strip.isVisible()

    def test_the_active_tools_own_style_is_what_it_shows(self):
        overlay = _styled_overlay()

        overlay.bar.select_tool("rect")

        assert overlay.bar._style_dot.style == overlay.tools.styles.of("rect")

    def test_opening_a_family_menu_closes_the_popover(self):
        # One menu at a time, and the popover counts as one.
        overlay = _styled_overlay()
        QTest.mouseClick(overlay.bar._tool_buttons["shapes"], Qt.MouseButton.LeftButton)
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)

        QTest.mouseClick(overlay.bar._tool_buttons["shapes"].notch, Qt.MouseButton.LeftButton)

        assert overlay.menus.families["shapes"].isVisible()
        assert not overlay.tools.style_popover.isVisible()


class TestStylePopoverSections:
    """#68: 'The popover shows only what the active tool supports
    (STYLE_SECTIONS) ... A section the tool cannot use is not rendered --
    never rendered and inert.'"""

    @pytest.mark.parametrize(
        "tool,sections",
        [(tool, sections) for tool, sections in tokens.STYLE_SECTIONS.items() if sections],
    )
    def test_each_tool_shows_its_own_sections_and_no_others(self, tool, sections):
        popover = StylePopover(ToolStyles())

        popover.set_tool(tool)

        assert popover.sections() == sections

    def test_a_section_left_out_leaves_no_gap_where_it_would_be(self):
        popover = StylePopover(ToolStyles())
        popover.set_tool("pen")
        popover.grab()

        assert popover._fill_button.isHidden() and popover._dash_button.isHidden()
        assert popover._size_slider.geometry().left() == 0

    def test_a_redaction_is_one_row(self):
        styles = ToolStyles()
        blur = StylePopover(styles)
        blur.set_tool("blur")
        rect = StylePopover(styles)
        rect.set_tool("rect")
        metric = tokens.BarMetric

        assert blur._colour_row.isHidden()
        assert rect.height() == (
            2 * (metric.BORDER + metric.STYLE_PAD_V)
            + metric.SWATCH_H
            + metric.STYLE_ROW_GAP
            + metric.CYCLE_H
        )
        assert blur.height() < rect.height() - metric.SWATCH_H

    @pytest.mark.parametrize("before,after", [("pen", "rect"), ("rect", "pen"), ("blur", "arrow")])
    def test_switching_tools_sizes_the_popover_for_the_new_tool_at_once(self, before, after):
        # A popover already laid out for one tool, then handed another, kept
        # the first tool's height until Qt's layout event arrived -- so the
        # first open after switching from the pen to a rectangle cut the fill
        # and line buttons off at the bottom.
        styles = ToolStyles()
        popover = StylePopover(styles)
        popover.set_tool(before)
        popover.grab()
        QApplication.processEvents()

        popover.set_tool(after)

        settled = StylePopover(styles)
        settled.set_tool(after)
        settled.grab()
        QApplication.processEvents()
        settled.adjustSize()
        assert popover.height() == settled.height()
        if after == "rect":
            metric = tokens.BarMetric
            assert popover.height() == (
                2 * (metric.BORDER + metric.STYLE_PAD_V)
                + metric.SWATCH_H
                + metric.STYLE_ROW_GAP
                + metric.CYCLE_H
            )

    def test_switching_tools_swaps_the_sections(self):
        popover = StylePopover(ToolStyles())
        popover.set_tool("blur")

        popover.set_tool("arrow")

        assert popover.sections() == ["color", "dash", "size"]

    def test_the_size_slider_is_named_for_what_it_sizes(self):
        popover = StylePopover(ToolStyles())

        popover.set_tool("text")
        text = popover._size_slider.toolTip()
        popover.set_tool("pen")

        assert text == "Text size — [ ]"
        assert popover._size_slider.toolTip() == "Stroke — [ ]"


class TestStylePopoverComposition:
    """#68: 216px wide; seven swatches and `+` across one row; a slider with
    a mono readout -- and nothing in it that takes the keyboard.
    """

    @staticmethod
    def _laid_out(tool="rect") -> StylePopover:
        popover = StylePopover(ToolStyles())
        popover.set_tool(tool)
        popover.grab()
        return popover

    def test_it_is_the_handoffs_width(self):
        popover = self._laid_out()

        assert popover.width() == tokens.BarMetric.MENU_W_STYLE
        assert popover.grab().deviceIndependentSize().width() == tokens.BarMetric.MENU_W_STYLE

    def test_the_colour_row_is_the_seven_swatches_then_plus(self):
        popover = self._laid_out()
        row = [*popover._swatch_buttons.values(), popover._custom_button]

        lefts = [button.geometry().left() for button in row]

        assert list(popover._swatch_buttons) == [hex for _name, hex in tokens.INK_SWATCHES]
        assert lefts == sorted(set(lefts))

    def test_the_eight_share_the_row_and_fit_inside_it(self):
        popover = self._laid_out()
        row = [*popover._swatch_buttons.values(), popover._custom_button]
        widths = [button.width() for button in row]

        assert max(widths) - min(widths) <= 1
        assert row[-1].geometry().right() < popover._colour_row.width()
        inset = tokens.BarMetric.STYLE_PAD_H + tokens.BarMetric.BORDER
        assert popover._colour_row.width() == tokens.BarMetric.MENU_W_STYLE - 2 * inset

    def test_each_swatch_names_its_key(self):
        popover = self._laid_out()

        tooltips = [button.toolTip() for button in popover._swatch_buttons.values()]

        assert tooltips == [
            f"{name} — {index}" for index, (name, _hex) in enumerate(tokens.INK_SWATCHES, 1)
        ]

    def test_the_sliders_cover_the_handoffs_ranges(self):
        popover = self._laid_out()

        assert (popover._size_slider.minimum(), popover._size_slider.maximum()) == (
            tokens.STROKE_RANGE
        )
        assert (popover._strength_slider.minimum(), popover._strength_slider.maximum()) == (
            tokens.STRENGTH_RANGE
        )

    def test_the_readouts_hold_their_width_and_read_the_style(self):
        styles = ToolStyles()
        popover = StylePopover(styles)
        popover.set_tool("pen")
        size_readout = popover._size_readout.text()
        popover.set_tool("blur")

        assert popover._size_readout.minimumWidth() == tokens.BarMetric.READOUT_W_SIZE
        assert popover._strength_readout.minimumWidth() == tokens.BarMetric.READOUT_W_STRENGTH
        assert size_readout == f"{styles.of('pen').size}px"
        assert popover._strength_readout.text() == str(styles.of("blur").strength)

    def test_nothing_in_it_takes_the_keyboard(self):
        # A focused slider or button would keep 1-7, [ ] and D from the
        # window -- the keys the one-row layout is only worth having with.
        popover = self._laid_out()

        focusable = [
            type(child).__name__
            for child in popover.findChildren(QWidget)
            if child.focusPolicy() != Qt.FocusPolicy.NoFocus
        ]

        assert focusable == []


class TestStylePopoverFill:
    """Glass like the family menus: a translucent paint, not a translucent
    widget, so every control on it stays opaque.
    """

    def test_background_pixel_is_painted_at_the_menu_alpha(self):
        popover = StylePopover(ToolStyles())
        popover.set_tool("pen")

        rendered = popover.grab().toImage()
        # Top padding, mid-width: inside the rounded fill, above every
        # control.
        sampled = pixel(rendered, popover.width() // 2, 3)

        assert sampled.alpha() == pytest.approx(round(tokens.BarColor.MENU_BG_ALPHA * 255), abs=2)
        assert _close_to(sampled, tokens.BarColor.MENU_BG, tolerance=2)

    def test_control_pixels_stay_fully_opaque_over_it(self):
        popover = StylePopover(ToolStyles())
        popover.set_tool("pen")

        rendered = popover.grab().toImage()
        button = popover._swatch_buttons[tokens.INK_SWATCHES[1][1]]
        rect = QRect(button.mapTo(popover, QPoint(0, 0)), button.size())
        alphas = [
            pixel(rendered, x, y).alpha()
            for x in range(rect.left(), rect.right())
            for y in range(rect.top(), rect.bottom())
        ]

        assert max(alphas) == 255


class TestStylePopoverSwatches:
    """The picked colour is ringed, and picking one changes the colour the
    tool's next mark is drawn in -- that tool's, and no other's.
    """

    def test_the_tools_own_colour_is_ringed(self):
        styles = ToolStyles()
        popover = StylePopover(styles)

        popover.set_tool("rect")

        ringed = [hex for hex, button in popover._swatch_buttons.items() if button.is_selected]
        assert ringed == [styles.of("rect").colour]

    def test_a_colour_no_swatch_holds_rings_none(self):
        # The highlighter's seed amber is not one of the seven.
        popover = StylePopover(ToolStyles())

        popover.set_tool("highlighter")

        assert not any(button.is_selected for button in popover._swatch_buttons.values())

    def test_clicking_a_swatch_sets_the_tools_colour_and_moves_the_ring(self):
        styles = ToolStyles()
        popover = StylePopover(styles)
        popover.set_tool("pen")
        received = Mock()
        popover.styleChanged.connect(received)
        _name, target = tokens.INK_SWATCHES[4]

        QTest.mouseClick(popover._swatch_buttons[target], Qt.MouseButton.LeftButton)

        assert styles.of("pen").colour == target
        assert styles.of("rect") == ToolStyles().of("rect")
        assert [h for h, b in popover._swatch_buttons.items() if b.is_selected] == [target]
        received.assert_called_once_with("pen")

    def test_an_unpicked_swatch_paints_its_own_colour(self):
        _name, hex_colour = tokens.INK_SWATCHES[3]
        button = _SwatchButton("Emerald", hex_colour, "4")
        button.resize(tokens.BarMetric.SWATCH_H, tokens.BarMetric.SWATCH_H)

        rendered = button.grab().toImage()
        centre = pixel(rendered, button.width() / 2, button.height() / 2)

        assert _close_to(centre, hex_colour, tolerance=0)

    def test_the_picked_swatch_paints_the_double_ring(self):
        _name, hex_colour = tokens.INK_SWATCHES[1]
        button = _SwatchButton("Red", hex_colour, "2")
        button.set_selected(True)
        button.resize(tokens.BarMetric.SWATCH_H, tokens.BarMetric.SWATCH_H)

        rendered = button.grab().toImage()
        centre = pixel(rendered, button.width() / 2, button.height() / 2)
        # The outermost pixel, halfway down its flat side, is the light ring.
        edge = pixel(rendered, 0, button.height() / 2)

        assert _close_to(centre, hex_colour, tolerance=0)
        assert _close_to(edge, tokens.BarColor.SWATCH_RING, tolerance=12)


class TestStylePopoverCustomColour:
    """#68: 'A custom colour works as today's tray's does' -- `+` opens the
    colour dialog on the current colour, and what it returns is the tool's
    colour until something else is picked.
    """

    def _popover(self):
        styles = ToolStyles()
        popover = StylePopover(styles)
        popover.set_tool("arrow")
        return popover, styles

    def test_it_opens_the_dialog_on_the_tools_colour(self, monkeypatch):
        popover, styles = self._popover()
        seen = []
        monkeypatch.setattr(
            QColorDialog,
            "getColor",
            staticmethod(lambda initial, *a, **k: seen.append(initial) or QColor()),
        )

        QTest.mouseClick(popover._custom_button, Qt.MouseButton.LeftButton)

        assert seen == [QColor(styles.of("arrow").colour)]

    def test_a_colour_chosen_becomes_the_tools_colour(self, monkeypatch):
        popover, styles = self._popover()
        chosen = QColor("#336699")
        monkeypatch.setattr(QColorDialog, "getColor", staticmethod(lambda *a, **k: chosen))

        QTest.mouseClick(popover._custom_button, Qt.MouseButton.LeftButton)

        assert styles.of("arrow").colour == chosen.name()
        assert not any(button.is_selected for button in popover._swatch_buttons.values())

    def test_cancelling_the_dialog_changes_nothing(self, monkeypatch):
        popover, styles = self._popover()
        before = styles.of("arrow")
        # QColorDialog.getColor() returns an invalid QColor on Cancel.
        monkeypatch.setattr(QColorDialog, "getColor", staticmethod(lambda *a, **k: QColor()))

        QTest.mouseClick(popover._custom_button, Qt.MouseButton.LeftButton)

        assert styles.of("arrow") == before


class TestFillAndLineClickThrough:
    """#68: 'Fill and line are click-through: a click advances to the next
    state and the button shows the current one.'"""

    def test_a_fill_click_advances_through_the_cycle_and_wraps(self):
        styles = ToolStyles()
        popover = StylePopover(styles)
        popover.set_tool("ellipse")

        seen = [popover._fill_button.state]
        for _ in range(3):
            QTest.mouseClick(popover._fill_button, Qt.MouseButton.LeftButton)
            seen.append(popover._fill_button.state)

        assert seen == ["outline", "filled", "both", "outline"]
        assert styles.of("ellipse").fill == "outline"

    def test_a_line_click_advances_through_the_cycle_and_wraps(self):
        styles = ToolStyles()
        popover = StylePopover(styles)
        popover.set_tool("arrow")

        seen = [popover._dash_button.state]
        for _ in range(3):
            QTest.mouseClick(popover._dash_button, Qt.MouseButton.LeftButton)
            seen.append(styles.of("arrow").dash)

        assert seen == ["solid", "dashed", "dotted", "solid"]

    def test_the_tooltips_name_the_state_and_what_a_click_does(self):
        popover = StylePopover(ToolStyles())
        popover.set_tool("rect")  # seeded dashed, outline and filled

        assert popover._fill_button.toolTip() == "Fill · Outline and filled → click for Outline only"
        assert popover._dash_button.toolTip() == "Line · Dashed → click for Dotted — D"

    def test_the_button_shows_its_state(self):
        filled = _CycleButton("fill")
        filled.set_state("filled", "")
        outline = _CycleButton("fill")
        outline.set_state("outline", "")
        solid = _CycleButton("dash")
        solid.set_state("solid", "")
        dotted = _CycleButton("dash")
        dotted.set_state("dotted", "")

        filled_centre = pixel(filled.grab().toImage(), filled.width() / 2, filled.height() / 2)
        outline_centre = pixel(outline.grab().toImage(), outline.width() / 2, outline.height() / 2)

        assert _close_to(filled_centre, tokens.BarColor.CYCLE_GLYPH, tolerance=4)
        assert not _close_to(outline_centre, tokens.BarColor.CYCLE_GLYPH, tolerance=40)
        assert solid.grab().toImage() != dotted.grab().toImage()


class TestStyleShortcuts:
    """#68: '1-7 pick a colour, [ and ] step the stroke, D cycles line
    style' -- each on the active tool, and only on a tool with that section.
    """

    def _overlay(self, tool="pen"):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.bar.select_tool(tool)
        return overlay

    @pytest.mark.parametrize("number", range(1, 8))
    def test_a_number_picks_its_swatch(self, number):
        overlay = self._overlay()
        _name, hex_colour = tokens.INK_SWATCHES[number - 1]

        QTest.keyClick(overlay, getattr(Qt.Key, f"Key_{number}"))

        assert overlay.tools.styles.of("pen").colour == hex_colour
        assert overlay.bar._style_dot.style.colour == hex_colour

    def test_right_bracket_thickens_and_left_bracket_thins(self):
        overlay = self._overlay()
        start = overlay.tools.styles.of("pen").size

        QTest.keyClick(overlay, Qt.Key.Key_BracketRight)
        thicker = overlay.tools.styles.of("pen").size
        QTest.keyClick(overlay, Qt.Key.Key_BracketLeft)
        QTest.keyClick(overlay, Qt.Key.Key_BracketLeft)

        assert thicker == start + 1
        assert overlay.tools.styles.of("pen").size == start - 1
        assert overlay.bar._style_dot.style.size == start - 1

    def test_the_brackets_stop_at_the_ends_of_the_range(self):
        overlay = self._overlay()
        low, high = tokens.STROKE_RANGE
        overlay.tools.styles.update("pen", size=low)

        QTest.keyClick(overlay, Qt.Key.Key_BracketLeft)
        at_low = overlay.tools.styles.of("pen").size
        overlay.tools.styles.update("pen", size=high)
        QTest.keyClick(overlay, Qt.Key.Key_BracketRight)

        assert (at_low, overlay.tools.styles.of("pen").size) == (low, high)

    def test_the_brackets_step_a_redactions_strength(self):
        overlay = self._overlay("pixelate")
        start = overlay.tools.styles.of("pixelate").strength

        QTest.keyClick(overlay, Qt.Key.Key_BracketRight)

        assert overlay.tools.styles.of("pixelate").strength == start + 1

    def test_d_cycles_the_line_style(self):
        overlay = self._overlay("arrow")

        seen = []
        for _ in range(3):
            QTest.keyClick(overlay, Qt.Key.Key_D)
            seen.append(overlay.tools.styles.of("arrow").dash)

        assert seen == ["dashed", "dotted", "solid"]

    def test_a_key_for_a_section_the_tool_lacks_does_nothing(self):
        pen = self._overlay("pen")
        blur = self._overlay("blur")
        eraser = self._overlay("eraser")

        QTest.keyClick(pen, Qt.Key.Key_D)
        QTest.keyClick(blur, Qt.Key.Key_2)
        QTest.keyClick(eraser, Qt.Key.Key_BracketRight)

        assert pen.tools.styles.of("pen") == ToolStyles().of("pen")
        assert blur.tools.styles.of("blur") == ToolStyles().of("blur")
        assert eraser.tools.styles.of("eraser") == ToolStyles().of("eraser")

    def test_a_key_styles_only_the_active_tool(self):
        overlay = self._overlay("pen")

        QTest.keyClick(overlay, Qt.Key.Key_2)
        QTest.keyClick(overlay, Qt.Key.Key_R)

        assert overlay.tools.styles.of("rect") == ToolStyles().of("rect")
        assert overlay.bar._style_dot.style == overlay.tools.styles.of("rect")

    def test_the_keys_yield_to_a_label_being_typed(self):
        overlay = self._overlay("pen")
        label = QLineEdit(overlay)
        label.setFocus()

        QTest.keyClick(overlay, Qt.Key.Key_2)

        assert overlay.tools.styles.of("pen") == ToolStyles().of("pen")


class TestStylePopoverOverlayIntegration:
    """The popover wired into `OverlayWindow`: where it opens, what keeps it
    open, and that what it sets is what the next mark is drawn with.
    """

    def test_it_opens_above_the_bar_centred_on_the_dot(self):
        overlay = _styled_overlay()
        overlay.bar.select_tool("rect")

        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)

        popover = overlay.tools.style_popover.geometry()
        bar = overlay.bar.geometry()
        dot = overlay.bar.style_dot_rect(overlay)
        assert popover.bottom() + tokens.BarMetric.MENU_OFFSET < bar.top()
        assert popover.center().x() == pytest.approx(dot.center().x(), abs=1)

    def test_it_stays_open_across_picks_and_keys(self, monkeypatch):
        overlay = _styled_overlay()
        overlay.bar.select_tool("rect")
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)
        popover = overlay.tools.style_popover
        monkeypatch.setattr(QColorDialog, "getColor", staticmethod(lambda *a, **k: QColor("#123456")))

        still_open = []
        for pick in (
            lambda: QTest.mouseClick(
                popover._swatch_buttons[tokens.INK_SWATCHES[2][1]], Qt.MouseButton.LeftButton
            ),
            lambda: QTest.mouseClick(popover._fill_button, Qt.MouseButton.LeftButton),
            lambda: QTest.mouseClick(popover._dash_button, Qt.MouseButton.LeftButton),
            lambda: popover._size_slider.setValue(12),
            lambda: QTest.mouseClick(popover._custom_button, Qt.MouseButton.LeftButton),
            lambda: QTest.keyClick(overlay, Qt.Key.Key_5),
            lambda: QTest.keyClick(overlay, Qt.Key.Key_BracketRight),
            lambda: QTest.keyClick(overlay, Qt.Key.Key_D),
        ):
            pick()
            still_open.append(popover.isVisible())

        assert still_open == [True] * 8
        assert overlay.bar._style_dot.is_open

    def test_what_it_shows_follows_each_pick(self):
        overlay = _styled_overlay()
        overlay.bar.select_tool("pen")
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)
        popover = overlay.tools.style_popover

        QTest.keyClick(overlay, Qt.Key.Key_3)
        QTest.keyClick(overlay, Qt.Key.Key_BracketRight)

        _name, hex_colour = tokens.INK_SWATCHES[2]
        assert popover._swatch_buttons[hex_colour].is_selected
        assert popover._size_slider.value() == overlay.tools.styles.of("pen").size
        assert popover._size_readout.text() == f"{overlay.tools.styles.of('pen').size}px"

    def test_a_tools_style_survives_a_switch_to_another_and_back(self):
        overlay = _styled_overlay()
        overlay.bar.select_tool("rect")
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)
        popover = overlay.tools.style_popover
        _name, violet = tokens.INK_SWATCHES[4]
        QTest.mouseClick(popover._swatch_buttons[violet], Qt.MouseButton.LeftButton)
        QTest.mouseClick(popover._fill_button, Qt.MouseButton.LeftButton)
        popover._size_slider.setValue(14)
        rect = overlay.tools.styles.of("rect")
        pen = overlay.tools.styles.of("pen")

        QTest.keyClick(overlay, Qt.Key.Key_P)
        on_the_pen = (popover.tool, overlay.bar._style_dot.style)
        QTest.keyClick(overlay, Qt.Key.Key_R)

        assert on_the_pen == ("pen", pen)
        assert overlay.tools.styles.of("rect") == rect
        assert (rect.colour, rect.size) == (violet, 14)
        assert popover._swatch_buttons[violet].is_selected
        assert popover._fill_button.state == rect.fill
        assert overlay.bar._style_dot.style == rect

    def test_a_fill_and_line_pick_reach_the_next_mark_drawn(self):
        overlay = _styled_overlay()
        overlay.bar.select_tool("ellipse")
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)
        QTest.mouseClick(overlay.tools.style_popover._fill_button, Qt.MouseButton.LeftButton)
        QTest.mouseClick(overlay.tools.style_popover._dash_button, Qt.MouseButton.LeftButton)
        # Closed first: a press on the frame while it is open only closes it.
        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(450, 250))
        QTest.mouseMove(overlay, QPoint(600, 330))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(600, 330))

        mark = overlay.ink.marks[-1]
        assert isinstance(mark, Ellipse)
        assert (mark.fill, mark.dash) == ("filled", "dashed")
        assert mark.colour == QColor(tokens.DEFAULT_STYLE["ellipse"]["color"])
        assert mark.stroke_width == tokens.DEFAULT_STYLE["ellipse"]["size"]

    def test_a_strength_reaches_the_next_redaction(self):
        overlay = _styled_overlay()
        overlay.bar.select_tool("blur")
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)
        overlay.tools.style_popover._strength_slider.setValue(17)
        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(450, 250))
        QTest.mouseMove(overlay, QPoint(600, 330))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(600, 330))

        assert overlay.ink.marks[-1].strength == 17

    def test_a_key_to_another_tool_keeps_it_open_for_that_tool(self):
        # A key changes the tool without dismissing anything, so the popover
        # follows it, and is placed again for its new height.
        overlay = _styled_overlay()
        overlay.bar.select_tool("blur")
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)
        popover = overlay.tools.style_popover

        QTest.keyClick(overlay, Qt.Key.Key_P)

        assert popover.isVisible()
        assert popover.sections() == ["color", "size"]
        assert popover.geometry().bottom() < overlay.bar.geometry().top()

    def test_a_key_to_a_tool_with_nothing_to_style_closes_it(self):
        overlay = _styled_overlay()
        overlay.bar.select_tool("pen")
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)

        QTest.keyClick(overlay, Qt.Key.Key_E)

        assert not overlay.tools.style_popover.isVisible()
        assert not overlay.bar._style_dot.is_open

    def test_clicking_another_tool_closes_it(self):
        overlay = _styled_overlay()
        overlay.bar.select_tool("pen")
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)

        QTest.mouseClick(overlay.bar._tool_buttons["text"], Qt.MouseButton.LeftButton)

        assert not overlay.tools.style_popover.isVisible()
        assert overlay.tool_hint.strip.isVisible()

    def test_escape_closes_it_before_anything_else(self):
        overlay = _styled_overlay()
        overlay.bar.select_tool("pen")
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)
        selection = QRect(overlay.selection.rect)

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert not overlay.tools.style_popover.isVisible()
        assert overlay.selection.rect == selection

    def test_the_tool_hint_gives_way_to_it_and_comes_back(self):
        overlay = _styled_overlay()
        overlay.bar.select_tool("pen")
        assert overlay.tool_hint.strip.isVisible()

        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)
        while_open = overlay.tool_hint.strip.isVisible()
        overlay.bar._tool_buttons["eraser"].hovered.emit("eraser")
        on_hover = overlay.tool_hint.strip.isVisible()
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)

        assert (while_open, on_hover) == (False, False)
        assert overlay.tool_hint.strip.isVisible()

    def test_it_hides_when_the_selection_is_cleared(self):
        overlay = _styled_overlay()
        overlay.bar.select_tool("pen")
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)

        overlay.set_selection(None)

        assert not overlay.tools.style_popover.isVisible()
        assert not overlay.bar._style_dot.is_open

    def test_it_stays_down_while_the_overlay_itself_is_not_shown(self):
        # None of this file's pixel-sampling OverlayWindow tests call
        # .show(), so the popover may not start painting into a grab() they
        # did not ask for.
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(50, 50, 50, 50))

        overlay.tools.on_selected("pen")
        overlay.tools.toggle_style()

        assert overlay.tools.style_popover.isHidden()

    def test_a_click_on_its_slider_leaves_the_keys_with_the_window(self):
        overlay = _styled_overlay()
        overlay.bar.select_tool("pen")
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)
        slider = overlay.tools.style_popover._size_slider

        QTest.mouseClick(slider, Qt.MouseButton.LeftButton, pos=QPoint(slider.width() - 3, slider.height() // 2))
        QTest.keyClick(overlay, Qt.Key.Key_6)

        assert overlay.focusWidget() is not slider
        assert overlay.tools.styles.of("pen").colour == tokens.INK_SWATCHES[5][1]

    def test_the_style_is_there_on_the_next_snip(self):
        # Remembered for the session: every overlay is built fresh, and the
        # style set on one is still set on the next.
        first = _styled_overlay()
        first.bar.select_tool("pen")
        QTest.keyClick(first, Qt.Key.Key_3)
        first.close()

        second = _styled_overlay()
        second.bar.select_tool("pen")

        assert second.tools.styles is session_styles
        assert second.tools.styles.of("pen").colour == tokens.INK_SWATCHES[2][1]
        assert second.bar._style_dot.style.colour == tokens.INK_SWATCHES[2][1]


class TestTheOpeningTool:
    """Which tool the stills bar arms when it first comes up: the one chosen
    in Settings, none at all, or -- with "Remember my last tool" on -- the
    one the last snip ended on."""

    def test_nothing_stored_opens_on_the_pen(self):
        overlay = _styled_overlay()

        assert overlay.bar.active_tool == "pen"

    @pytest.mark.parametrize("tool", ["arrow", "text", "blur", "callout", "spotlight"])
    def test_the_bar_opens_on_the_tool_settings_chose(self, tool):
        setup_desktop.save_default_tool(tool)

        overlay = _styled_overlay()

        assert overlay.bar.active_tool == tool

    def test_a_family_tool_is_what_its_slot_shows(self):
        # Opening on Arrow must also put Arrow on the shapes slot, or the
        # bar shows a rectangle while an arrow draws.
        setup_desktop.save_default_tool("arrow")

        overlay = _styled_overlay()

        assert overlay.bar.family_choice("shapes") == "arrow"

    def test_no_tool_arms_nothing(self):
        setup_desktop.save_default_tool(tokens.OPENING_TOOL_NONE)

        overlay = _styled_overlay()

        assert overlay.bar.active_tool is None

    def test_no_tool_means_a_press_inside_the_selection_draws_nothing(self):
        setup_desktop.save_default_tool(tokens.OPENING_TOOL_NONE)
        overlay = _styled_overlay()

        QTest.mousePress(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            QPoint(500, 300),
        )
        QTest.mouseMove(overlay, QPoint(600, 380))
        QTest.mouseRelease(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            QPoint(600, 380),
        )

        assert not overlay.ink.marks

    def test_remembering_opens_on_the_tool_the_last_snip_ended_on(self):
        setup_desktop.save_remember_tool(True)
        first = _styled_overlay()
        first.bar.select_tool("step")
        first.close()

        second = _styled_overlay()

        assert second.bar.active_tool == "step"

    def test_without_remembering_the_last_tool_is_not_kept(self):
        first = _styled_overlay()
        first.bar.select_tool("step")
        first.close()

        second = _styled_overlay()

        assert second.bar.active_tool == "pen"

    @pytest.mark.parametrize("tool", ["eraser", "eyedropper"])
    def test_ending_on_a_tool_nobody_starts_with_keeps_the_one_before(self, tool):
        setup_desktop.save_remember_tool(True)
        first = _styled_overlay()
        first.bar.select_tool("highlighter")
        first.bar.select_tool(tool)
        first.close()

        second = _styled_overlay()

        assert second.bar.active_tool == "highlighter"

    def test_a_snip_that_never_armed_a_tool_leaves_the_remembered_one(self):
        setup_desktop.save_remember_tool(True)
        setup_desktop.save_last_tool("text")
        frame = make_frame(image_size=(1600, 1000), logical_size=(1600, 1000))
        untouched = OverlayWindow(frame)
        untouched.show()
        QTest.qWaitForWindowExposed(untouched)
        untouched.close()

        assert setup_desktop.load_opening_tool() == "text"


class TestSavedStyleDefaultsReachTheOverlay:
    """What Settings -> Annotation saves is what the tools draw with."""

    def test_the_default_ink_and_a_tools_own_defaults_seed_the_tools(self):
        setup_desktop.save_default_ink("#ff8800")
        setup_desktop.save_tool_defaults({"rect": {"color": "#00ff00", "dash": "dotted"}})

        overlay = _styled_overlay()

        assert overlay.tools.styles.of("pen").colour == "#ff8800"
        assert (overlay.tools.styles.of("rect").colour, overlay.tools.styles.of("rect").dash) == (
            "#00ff00", "dotted"
        )
        # The style dot shows the armed tool's seeded colour.
        assert overlay.bar._style_dot.style.colour == "#ff8800"

    def test_the_next_snip_keeps_a_colour_picked_on_this_one(self):
        setup_desktop.save_default_ink("#ff8800")
        first = _styled_overlay()
        first.tools.styles.update("pen", colour="#123456")
        first.close()

        second = _styled_overlay()

        assert second.tools.styles.of("pen").colour == "#123456"
