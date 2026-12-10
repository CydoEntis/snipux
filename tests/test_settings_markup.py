"""Settings' Markup page: how the drawing tools start, and the watermark."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QColorDialog, QMessageBox

from snipux import setup_desktop
from snipux.design import tokens
from snipux.settings.pages.markup import MarkupPage
from snipux.settings.writer import Writer


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def _page(config_dir) -> MarkupPage:
    page = MarkupPage(Writer(config_dir))
    page.told = []
    page.writer.saved.connect(page.told.append)
    return page


def _pick(dropdown, value) -> None:
    """Choose `value` as a click in the list would."""
    index = dropdown.findData(value)
    assert index >= 0
    dropdown.setCurrentIndex(index)
    dropdown.activated.emit(index)


def _picture(tmp_path, name="logo.png"):
    image = QImage(64, 32, QImage.Format.Format_ARGB32)
    image.fill(QColor(255, 0, 255))
    path = tmp_path / "pictures" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    assert image.save(str(path))
    return path


def test_opening_it_writes_nothing(tmp_path):
    page = _page(tmp_path)
    page.writer.flush()

    assert not setup_desktop.config_path(tmp_path).exists()


class TestOpeningTool:
    def test_it_offers_every_opening_tool_and_last_used(self, tmp_path):
        tools = _page(tmp_path).annotation.opening_tool

        offered = [tools.itemData(i) for i in range(tools.count())]

        assert offered == [*tokens.OPENING_TOOLS, "last"]

    def test_picking_a_tool_writes_only_it(self, tmp_path):
        page = _page(tmp_path)

        _pick(page.annotation.opening_tool, "arrow")

        assert page.told == ["default_tool"]
        assert setup_desktop.load_default_tool(tmp_path) == "arrow"

    def test_last_used_turns_remembering_on_and_keeps_the_tool(self, tmp_path):
        setup_desktop.save_default_tool("arrow", tmp_path)
        page = _page(tmp_path)

        _pick(page.annotation.opening_tool, "last")

        assert setup_desktop.load_remember_tool(tmp_path)
        assert setup_desktop.load_default_tool(tmp_path) == "arrow"

    def test_picking_a_tool_stops_remembering(self, tmp_path):
        setup_desktop.save_remember_tool(True, tmp_path)
        page = _page(tmp_path)
        assert page.annotation.opening_tool.value() == "last"

        _pick(page.annotation.opening_tool, "text")

        assert not setup_desktop.load_remember_tool(tmp_path)
        assert setup_desktop.load_default_tool(tmp_path) == "text"


class TestInkAndHints:
    def test_the_ink_starts_as_each_tools_own(self, tmp_path):
        assert _page(tmp_path).annotation.ink.value() is None

    def test_a_swatch_is_saved_and_named(self, tmp_path):
        page = _page(tmp_path)

        page.annotation.ink.swatches.buttons["#ef4444"].click()

        assert setup_desktop.load_default_ink(tmp_path) == "#ef4444"
        assert "Red" in page.annotation.ink_row.description.text()

    def test_each_tools_own_can_be_chosen_back(self, tmp_path):
        setup_desktop.save_default_ink("#ef4444", tmp_path)
        page = _page(tmp_path)

        page.annotation.ink.swatches.buttons[None].click()

        assert setup_desktop.load_default_ink(tmp_path) is None

    def test_a_stored_colour_with_no_swatch_still_shows(self, tmp_path):
        setup_desktop.save_default_ink("#ff8800", tmp_path)

        ink = _page(tmp_path).annotation.ink

        assert ink.swatches.buttons["#ff8800"].isChecked()

    def test_a_custom_colour_gets_a_swatch_and_is_saved(self, tmp_path):
        page = _page(tmp_path)

        page.annotation.ink.choose("#123456")

        assert page.annotation.ink.swatches.buttons["#123456"].isChecked()
        assert setup_desktop.load_default_ink(tmp_path) == "#123456"

    def test_a_cancelled_colour_dialog_changes_nothing(self, tmp_path, monkeypatch):
        monkeypatch.setattr(QColorDialog, "getColor", lambda *args: QColor())
        page = _page(tmp_path)

        page.annotation.ink.custom.click()

        assert page.told == []

    def test_the_hint_bar_is_off_until_turned_on(self, tmp_path):
        page = _page(tmp_path)
        assert page.annotation.hints.value() is False

        page.annotation.hints.toggle.click()

        assert setup_desktop.load_hints_enabled(tmp_path)


class TestPerToolDefaults:
    def test_every_tool_with_something_to_set_has_a_row(self, tmp_path):
        rows = _page(tmp_path).tool_defaults.rows

        assert list(rows) == [t for t in tokens.TOOLS if tokens.STYLE_SECTIONS.get(t)]

    @pytest.mark.parametrize("tool", ["pen", "rect", "blur", "highlighter", "stamp"])
    def test_a_row_has_the_controls_its_style_popover_has(self, tmp_path, tool):
        row = _page(tmp_path).tool_defaults.rows[tool]

        assert set(row.controls) == set(tokens.STYLE_SECTIONS[tool])

    def test_a_row_shows_what_the_tool_ships_with(self, tmp_path):
        controls = _page(tmp_path).tool_defaults.rows["rect"].controls

        assert controls["size"].value() == tokens.DEFAULT_STYLE["rect"]["size"]
        assert controls["dash"].value() == tokens.DEFAULT_STYLE["rect"]["dash"]
        assert controls["color"].colour() is None

    def test_changes_are_kept_per_tool(self, tmp_path):
        page = _page(tmp_path)
        rows = page.tool_defaults.rows

        _pick(rows["rect"].controls["dash"], "dotted")
        rows["rect"].controls["size"].track.setValue(9)
        rows["blur"].controls["strength"].track.setValue(14)
        page.writer.flush()

        assert setup_desktop.load_tool_defaults(tmp_path) == {
            "rect": {"dash": "dotted", "size": 9},
            "blur": {"strength": 14},
        }

    def test_a_drag_is_written_once_it_stops(self, tmp_path):
        page = _page(tmp_path)

        page.tool_defaults.rows["pen"].controls["size"].track.setValue(12)

        assert page.told == []
        page.writer.flush()
        assert page.told == ["tool_defaults"]

    def test_setting_a_value_back_to_how_it_shipped_forgets_it(self, tmp_path):
        setup_desktop.save_tool_defaults({"rect": {"dash": "dotted"}}, tmp_path)
        page = _page(tmp_path)

        _pick(page.tool_defaults.rows["rect"].controls["dash"],
              tokens.DEFAULT_STYLE["rect"]["dash"])

        assert setup_desktop.load_tool_defaults(tmp_path) == {}

    def test_a_tool_can_keep_its_own_colour_under_a_default_ink(self, tmp_path):
        setup_desktop.save_default_ink("#38bdf8", tmp_path)
        page = _page(tmp_path)

        _pick(page.tool_defaults.rows["highlighter"].controls["color"], "#facc15")

        assert setup_desktop.load_tool_defaults(tmp_path) == {
            "highlighter": {"color": "#facc15"}
        }

    def test_the_default_colour_is_named_for_the_ink_once_there_is_one(self, tmp_path):
        page = _page(tmp_path)
        colour = page.tool_defaults.rows["rect"].controls["color"]
        assert colour.currentText() == "Default"

        page.annotation.ink.swatches.buttons["#38bdf8"].click()

        assert colour.currentText() == "Ink colour"

    def test_a_stored_custom_colour_is_shown(self, tmp_path):
        setup_desktop.save_tool_defaults({"pen": {"color": "#123456"}}, tmp_path)

        colour = _page(tmp_path).tool_defaults.rows["pen"].controls["color"]

        assert colour.currentText() == "#123456"

    def test_custom_opens_the_colour_dialog(self, tmp_path, monkeypatch):
        monkeypatch.setattr(QColorDialog, "getColor", lambda *args: QColor("#123456"))
        page = _page(tmp_path)

        _pick(page.tool_defaults.rows["pen"].controls["color"], "custom")

        assert setup_desktop.load_tool_defaults(tmp_path) == {"pen": {"color": "#123456"}}

    def test_reset_all_clears_every_tool(self, tmp_path):
        setup_desktop.save_tool_defaults(
            {"rect": {"dash": "dotted"}, "pen": {"size": 12}}, tmp_path
        )
        page = _page(tmp_path)

        page.tool_defaults.reset.click()

        assert setup_desktop.load_tool_defaults(tmp_path) == {}
        pen = page.tool_defaults.rows["pen"].controls["size"]
        assert pen.value() == tokens.DEFAULT_STYLE["pen"]["size"]


class TestWatermark:
    def test_it_opens_on_text_showing_only_the_text_fields(self, tmp_path):
        mark = _page(tmp_path).watermark

        assert mark.kind.value() == "text"
        assert not mark.text.isHidden() and mark.image.isHidden()

    def test_switching_to_image_swaps_the_fields_and_is_saved(self, tmp_path):
        page = _page(tmp_path)

        page.watermark.kind.buttons["image"].click()

        assert page.watermark.text.isHidden() and not page.watermark.image.isHidden()
        assert setup_desktop.load_watermark_kind(tmp_path) == "image"

    def test_typing_is_saved_once_it_stops(self, tmp_path):
        page = _page(tmp_path)

        QTest.keyClicks(page.watermark.text.field, "acme")

        assert page.told == []
        page.writer.flush()
        assert setup_desktop.load_watermark_text(tmp_path) == "acme"

    def test_colour_font_and_box_are_saved_as_they_change(self, tmp_path):
        page = _page(tmp_path)
        text = page.watermark.text
        colour = tokens.WATERMARK_SWATCHES[3][1]
        # Whatever this machine lists first after Default.
        family = text.font_choice.itemData(1)

        text.colour.swatches.buttons[colour].click()
        _pick(text.font_choice, family)
        text.backing.toggle.click()

        assert setup_desktop.load_watermark_color(tmp_path) == colour.lower()
        assert setup_desktop.load_watermark_font(tmp_path) == family
        assert setup_desktop.load_watermark_backing(tmp_path) is False

    def test_it_opens_on_what_is_stored(self, tmp_path):
        setup_desktop.save_watermark_color("#123456", tmp_path)
        setup_desktop.save_watermark_font("No Such Family 9", tmp_path)
        setup_desktop.save_watermark_backing(False, tmp_path)

        text = _page(tmp_path).watermark.text

        assert text.colour.swatches.buttons["#123456"].isChecked()
        assert text.font_choice.value() == "No Such Family 9"
        assert text.backing.value() is False

    def test_choosing_an_image_keeps_a_copy_at_once(self, tmp_path):
        source = _picture(tmp_path)
        page = _page(tmp_path)

        page.watermark.image.choose(source)

        kept = setup_desktop.load_watermark_image(tmp_path)
        assert kept != source and kept.read_bytes() == source.read_bytes()
        assert "logo.png" in page.watermark.image.note.text()
        assert page.told == ["watermark_image"]

    def test_remove_forgets_the_image(self, tmp_path):
        setup_desktop.save_watermark_image(_picture(tmp_path), tmp_path)
        page = _page(tmp_path)

        page.watermark.image.remove_button.click()

        assert setup_desktop.load_watermark_image_name(tmp_path) is None
        assert page.watermark.image.thumb.text() == "No image"
        assert page.watermark.image.remove_button.isHidden()

    def test_a_file_that_is_not_an_image_is_refused(self, tmp_path, monkeypatch):
        warnings = []
        monkeypatch.setattr(
            QMessageBox, "warning", lambda parent, title, text: warnings.append(text)
        )
        notes = tmp_path / "notes.png"
        notes.write_text("these are notes")
        page = _page(tmp_path)

        page.watermark.image.choose(notes)

        assert len(warnings) == 1 and "notes.png" in warnings[0]
        assert page.told == []

    def test_a_kept_image_that_went_missing_is_named(self, tmp_path):
        setup_desktop.save_watermark_image(_picture(tmp_path), tmp_path)
        setup_desktop.load_watermark_image(tmp_path).unlink()

        image = _page(tmp_path).watermark.image

        assert image.thumb.text() == "Missing"
        assert "logo.png" in image.problem.text()
        assert not image.remove_button.isHidden()

    def test_the_preview_paints_the_mark_in_the_chosen_colour(self, tmp_path):
        page = _page(tmp_path)
        page.watermark.text.field.setText("ACME")
        page.watermark.text.colour.choose("#ff0000")
        page.resize(720, 1800)
        # Lays the page out, so the tile has the width it is painted at.
        page.grab()

        shown = page.watermark.preview.tiles[1].grab().toImage()

        # Reddish, not pure red: small antialiased type is mostly edges.
        pixels = (
            shown.pixelColor(x, y)
            for x in range(shown.width()) for y in range(shown.height())
        )
        assert any(c.red() > 100 and c.red() > 2 * max(c.green(), c.blue()) for c in pixels)

    def test_the_preview_paints_the_chosen_image(self, tmp_path):
        page = _page(tmp_path)
        page.watermark.image.choose(_picture(tmp_path))
        page.watermark.kind.buttons["image"].click()

        assert page.watermark.mark().image is not None
