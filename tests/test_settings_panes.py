"""Tests for Settings' Annotation, Watermark and Tray pages, and the
capability-gated switch on Saving."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from snipux import platform, setup_desktop
from snipux.design import tokens
from snipux.settings import SettingsWindow

# Whatever OS runs this, so it is the GNOME check these tests meet.
pytestmark = pytest.mark.usefixtures("gnome_conflict_check")


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # PySide6 needs a live QApplication to construct any QWidget, even
    # offscreen. Module-scoped, same as test_overlay.py's own.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestAnnotationDefaults:
    """Settings -> Annotation: the default ink every coloured tool starts
    with, and per-tool defaults for anything a tool's style popover
    offers."""

    def _window(self, tmp_path):
        return SettingsWindow(config_dir=tmp_path)

    # -- default ink ---------------------------------------------------

    def test_the_default_ink_starts_as_each_tools_own(self, tmp_path):
        window = self._window(tmp_path)

        assert window.annotation_pane.default_ink.value() is None
        assert window.annotation_pane.default_ink.text() == "Each tool's own"

    def test_a_swatch_is_named_and_saved(self, tmp_path):
        window = self._window(tmp_path)
        window.annotation_pane.default_ink.click()
        popup = window.annotation_pane.default_ink.popup_widget()
        red = next(s for s in popup.swatches if s.colour == "#ef4444")

        red.click()

        assert window.annotation_pane.default_ink.text() == "Red"
        assert window.changes.dirty
        window._save()
        assert setup_desktop.load_default_ink(tmp_path) == "#ef4444"

    def test_any_colour_can_be_typed_as_hex(self, tmp_path):
        window = self._window(tmp_path)
        window.annotation_pane.default_ink.click()
        popup = window.annotation_pane.default_ink.popup_widget()

        popup.hex.setText("ff8800")
        popup.hex.returnPressed.emit()

        assert window.annotation_pane.default_ink.value() == "#ff8800"
        assert window.annotation_pane.default_ink.text() == "#FF8800"

    def test_a_hex_that_is_not_a_colour_changes_nothing(self, tmp_path):
        window = self._window(tmp_path)
        window.annotation_pane.default_ink.click()
        popup = window.annotation_pane.default_ink.popup_widget()

        popup.hex.setText("#ff88")
        popup.hex.returnPressed.emit()

        assert window.annotation_pane.default_ink.value() is None
        assert not window.changes.dirty

    def test_each_tools_own_can_be_chosen_back(self, tmp_path):
        setup_desktop.save_default_ink("#ef4444", tmp_path)
        window = self._window(tmp_path)
        window.annotation_pane.default_ink.click()

        window.annotation_pane.default_ink.popup_widget().inherit.click()
        window._save()

        assert setup_desktop.load_default_ink(tmp_path) is None

    # -- per-tool defaults ---------------------------------------------

    @staticmethod
    def _pick_tool(window, tool):
        window.annotation_pane.tools.tool._choose(tool)

    def test_only_tools_with_something_to_set_are_offered(self, tmp_path):
        window = self._window(tmp_path)

        offered = window.annotation_pane.tools.tool.values()

        assert offered == [t for t in tokens.TOOLS if tokens.STYLE_SECTIONS.get(t)]
        assert "blackout" not in offered and "eraser" not in offered

    @pytest.mark.parametrize("tool", ["pen", "rect", "blur", "highlighter", "arrow"])
    def test_a_tool_shows_the_rows_its_style_popover_has_and_no_others(self, tmp_path, tool):
        window = self._window(tmp_path)

        self._pick_tool(window, tool)

        shown = [
            section for section, row in window.annotation_pane.tools.rows.items()
            if not row.isHidden()
        ]
        assert shown == [s for s in window.annotation_pane.tools.rows if s in tokens.STYLE_SECTIONS[tool]]

    def test_a_tool_shows_what_it_ships_with_until_changed(self, tmp_path):
        window = self._window(tmp_path)

        self._pick_tool(window, "rect")

        assert window.annotation_pane.tools.controls["size"].value() == tokens.DEFAULT_STYLE["rect"]["size"]
        assert window.annotation_pane.tools.controls["dash"].value() == tokens.DEFAULT_STYLE["rect"]["dash"]
        assert window.annotation_pane.tools.controls["fill"].value() == tokens.DEFAULT_STYLE["rect"]["fill"]
        assert window.annotation_pane.tools.controls["color"].value() is None

    def test_changes_are_kept_per_tool_and_saved_together(self, tmp_path):
        window = self._window(tmp_path)
        self._pick_tool(window, "rect")
        window.annotation_pane.tools.controls["dash"]._choose("dotted")
        window.annotation_pane.tools.controls["size"].slider.setValue(9)
        self._pick_tool(window, "pen")
        window.annotation_pane.tools.controls["size"].slider.setValue(12)
        self._pick_tool(window, "rect")

        # Back on the rectangle, its own changes are still what it shows.
        assert window.annotation_pane.tools.controls["dash"].value() == "dotted"
        assert window.annotation_pane.tools.controls["size"].value() == 9

        window._save()

        assert setup_desktop.load_tool_defaults(tmp_path) == {
            "rect": {"dash": "dotted", "size": 9},
            "pen": {"size": 12},
        }

    def test_setting_a_value_back_to_how_it_shipped_forgets_it(self, tmp_path):
        setup_desktop.save_tool_defaults({"rect": {"dash": "dotted"}}, tmp_path)
        window = self._window(tmp_path)
        self._pick_tool(window, "rect")

        window.annotation_pane.tools.controls["dash"]._choose(tokens.DEFAULT_STYLE["rect"]["dash"])
        window._save()

        assert setup_desktop.load_tool_defaults(tmp_path) == {}

    def test_a_tools_default_colour_follows_the_default_ink(self, tmp_path):
        window = self._window(tmp_path)
        self._pick_tool(window, "rect")
        window.annotation_pane.default_ink.click()
        popup = window.annotation_pane.default_ink.popup_widget()

        next(s for s in popup.swatches if s.colour == "#38bdf8").click()

        assert window.annotation_pane.tools.controls["color"]._inherit_colours == ["#38bdf8"]

    def test_a_tool_can_keep_its_own_colour_under_a_default_ink(self, tmp_path):
        # Choosing the shipped colour explicitly is how one tool opts out.
        setup_desktop.save_default_ink("#38bdf8", tmp_path)
        window = self._window(tmp_path)
        self._pick_tool(window, "highlighter")
        window.annotation_pane.tools.controls["color"].click()

        next(
            s for s in window.annotation_pane.tools.controls["color"].popup_widget().swatches if s.colour == "#facc15"
        ).click()
        window._save()

        assert setup_desktop.load_tool_defaults(tmp_path) == {
            "highlighter": {"color": "#facc15"}
        }

    def test_reset_all_tools_clears_every_tools_defaults(self, tmp_path):
        setup_desktop.save_tool_defaults(
            {"rect": {"dash": "dotted"}, "pen": {"size": 12}}, tmp_path
        )
        window = self._window(tmp_path)
        self._pick_tool(window, "rect")

        window.annotation_pane.tools.reset.click()

        assert window.annotation_pane.tools.controls["dash"].value() == tokens.DEFAULT_STYLE["rect"]["dash"]
        window._save()
        assert setup_desktop.load_tool_defaults(tmp_path) == {}


class TestTheWatermarkPage:
    """#69: what the stills bar's watermark stamps -- a line of text, or an
    image. Where it goes and how strongly are the bar's, per snip."""

    def _window(self, tmp_path, **kwargs):
        return SettingsWindow(config_dir=tmp_path, **kwargs)

    @staticmethod
    def _picture(tmp_path, name="logo.png", size=(64, 32)):
        image = QImage(*size, QImage.Format.Format_ARGB32)
        image.fill(QColor(255, 0, 255))
        path = tmp_path / "pictures" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        assert image.save(str(path))
        return path

    @staticmethod
    def _no_dialogs(monkeypatch) -> list:
        warnings = []
        monkeypatch.setattr(
            QMessageBox, "warning", lambda parent, title, text: warnings.append(text)
        )
        return warnings

    def test_the_rail_has_a_page_for_it_after_annotation(self, tmp_path):
        window = self._window(tmp_path)

        labels = [r.text().replace("&&", "&") for r in window.nav.group.buttons()]

        assert labels.index("Watermark") == labels.index("Annotation") + 1

    def test_its_row_opens_its_page(self, tmp_path):
        window = self._window(tmp_path)
        index = [identifier for identifier, _icon, _label in tokens.SETTINGS_NAV].index("watermark")

        window.nav.group.button(index).click()

        assert window._stack.currentWidget().widget().isAncestorOf(window.watermark_pane.text.field)

    def test_every_other_row_still_opens_its_own_page(self, tmp_path):
        window = self._window(tmp_path)
        pages = {
            "capture": window.capture_pane.recorder,
            "saving": window.saving_pane.snips.folder,
            "ink": window.annotation_pane.show_hints,
            "hide": window.hide_pane.file,
        }

        for index, (identifier, _icon, _label) in enumerate(tokens.SETTINGS_NAV):
            if identifier not in pages:
                continue
            window.nav.group.button(index).click()
            assert window._stack.currentWidget().widget().isAncestorOf(pages[identifier]), identifier

    def test_with_nothing_set_it_opens_on_text_and_no_image(self, tmp_path):
        window = self._window(tmp_path)

        assert window.watermark_pane.kind.cards["text"].isChecked()
        assert window.watermark_pane.text.field.text() == ""
        assert window.watermark_pane.image.thumb.text() == "No image"
        assert window.watermark_pane.image.note.text().startswith("No image chosen yet")
        assert not window.watermark_pane.image.remove_button.isEnabled()

    def test_it_opens_showing_what_is_stored(self, tmp_path):
        setup_desktop.save_watermark_kind("image", tmp_path)
        setup_desktop.save_watermark_text("acme", tmp_path)
        setup_desktop.save_watermark_image(self._picture(tmp_path), tmp_path)

        window = self._window(tmp_path)

        assert window.watermark_pane.kind.cards["image"].isChecked()
        assert window.watermark_pane.text.field.text() == "acme"
        assert not window.watermark_pane.image.thumb.pixmap().isNull()
        assert window.watermark_pane.image.note.text().startswith("logo.png · 64 × 32 px")
        assert window.watermark_pane.image.remove_button.isEnabled()
        assert not window.changes.dirty

    def test_typing_a_mark_chooses_text_and_marks_the_window_dirty(self, tmp_path):
        setup_desktop.save_watermark_kind("image", tmp_path)
        window = self._window(tmp_path)

        QTest.keyClicks(window.watermark_pane.text.field, "acme")

        assert window.watermark_pane.kind.cards["text"].isChecked()
        assert window.changes.dirty

    def test_choosing_an_image_shows_it_and_chooses_image(self, tmp_path):
        window = self._window(tmp_path)

        window.watermark_pane.image.choose(self._picture(tmp_path))

        assert window.watermark_pane.kind.cards["image"].isChecked()
        assert not window.watermark_pane.image.thumb.pixmap().isNull()
        assert "Snipux keeps its own copy" in window.watermark_pane.image.note.text()
        assert window.changes.dirty

    def test_nothing_is_written_until_save(self, tmp_path):
        window = self._window(tmp_path)
        window.watermark_pane.image.choose(self._picture(tmp_path))
        QTest.keyClicks(window.watermark_pane.text.field, "acme")

        assert setup_desktop.load_watermark_image_name(tmp_path) is None
        assert setup_desktop.load_watermark_text(tmp_path) == ""

    def test_save_keeps_a_copy_of_the_chosen_image(self, tmp_path):
        source = self._picture(tmp_path)
        window = self._window(tmp_path)
        window.watermark_pane.image.choose(source)

        window._save()

        kept = setup_desktop.load_watermark_image(tmp_path)
        assert kept is not None and kept != source
        assert kept.read_bytes() == source.read_bytes()
        assert setup_desktop.load_watermark_kind(tmp_path) == "image"

    def test_save_writes_the_kind_and_the_text(self, tmp_path):
        setup_desktop.save_watermark_kind("image", tmp_path)
        window = self._window(tmp_path)
        QTest.keyClicks(window.watermark_pane.text.field, "acme · internal")

        window._save()

        assert setup_desktop.load_watermark_kind(tmp_path) == "text"
        assert setup_desktop.load_watermark_text(tmp_path) == "acme · internal"

    def test_a_file_that_is_not_an_image_is_refused_on_the_spot(self, tmp_path, monkeypatch):
        warnings = self._no_dialogs(monkeypatch)
        not_a_picture = tmp_path / "notes.png"
        not_a_picture.write_text("these are notes")
        window = self._window(tmp_path)

        window.watermark_pane.image.choose(not_a_picture)

        assert len(warnings) == 1 and "notes.png" in warnings[0]
        assert window.watermark_pane.kind.cards["text"].isChecked()
        assert window.watermark_pane.image.thumb.text() == "No image"
        assert not window.changes.dirty

    def test_a_kept_image_that_went_missing_is_named_and_asked_for_again(self, tmp_path):
        setup_desktop.save_watermark_kind("image", tmp_path)
        setup_desktop.save_watermark_image(self._picture(tmp_path), tmp_path)
        setup_desktop.load_watermark_image(tmp_path).unlink()

        window = self._window(tmp_path)

        note = window.watermark_pane.image.note.text()
        assert window.watermark_pane.image.thumb.text() == "Missing"
        assert "logo.png" in note and "Choose the image again" in note
        assert window.watermark_pane.image.remove_button.isEnabled()

    def test_remove_then_save_forgets_the_image(self, tmp_path):
        setup_desktop.save_watermark_image(self._picture(tmp_path), tmp_path)
        window = self._window(tmp_path)

        window.watermark_pane.image.remove_button.click()

        assert window.watermark_pane.image.thumb.text() == "No image"
        assert not window.watermark_pane.image.remove_button.isEnabled()
        assert window.changes.dirty
        window._save()
        assert setup_desktop.load_watermark_image_name(tmp_path) is None

    def test_it_opens_on_the_kept_colour_font_and_plate(self, tmp_path):
        setup_desktop.save_watermark_color("#ef4444", tmp_path)
        setup_desktop.save_watermark_font("Georgia", tmp_path)
        setup_desktop.save_watermark_backing(False, tmp_path)

        window = self._window(tmp_path)

        picked = [s for s in window.watermark_pane.text.colour.swatches if s.isChecked()]
        assert [s.color for s in picked] == ["#ef4444"]
        assert window.watermark_pane.text.font.currentData() == "Georgia"
        assert window.watermark_pane.text.backing.switch.isChecked() is False

    def test_by_default_it_is_the_plates_light_type_in_the_app_font(self, tmp_path):
        window = self._window(tmp_path)

        assert window.watermark_pane.text.colour.swatches[0].isChecked()
        assert window.watermark_pane.text.font.currentIndex() == 0
        assert window.watermark_pane.text.font.currentData() == ""
        assert window.watermark_pane.text.backing.switch.isChecked()
        assert window.watermark_pane.text.colour.custom.isHidden()

    def test_a_swatch_font_and_plate_are_saved(self, tmp_path, monkeypatch):
        self._no_dialogs(monkeypatch)
        window = self._window(tmp_path)

        window.watermark_pane.text.colour.swatches[3].click()
        # Whatever this machine lists first after Default: CI's fonts are
        # not this desk's.
        family = window.watermark_pane.text.font.itemData(1)
        window.watermark_pane.text.font.setCurrentIndex(1)
        window.watermark_pane.text.backing.switch.setChecked(False)
        assert "Unsaved changes" in window._dirty_label.text()
        window._save()

        assert setup_desktop.load_watermark_color(tmp_path) == tokens.WATERMARK_SWATCHES[3][1].lower()
        assert setup_desktop.load_watermark_font(tmp_path) == family
        assert setup_desktop.load_watermark_backing(tmp_path) is False

    def test_a_custom_colour_gets_its_own_swatch_and_is_saved(self, tmp_path, monkeypatch):
        self._no_dialogs(monkeypatch)
        window = self._window(tmp_path)

        window.watermark_pane.text.colour.choose(QColor(18, 52, 86))

        assert not window.watermark_pane.text.colour.custom.isHidden()
        assert window.watermark_pane.text.colour.custom.isChecked()
        assert not any(s.isChecked() for s in window.watermark_pane.text.colour.swatches)
        window._save()
        assert setup_desktop.load_watermark_color(tmp_path) == "#123456"

    def test_a_cancelled_colour_dialog_changes_nothing(self, tmp_path):
        window = self._window(tmp_path)

        window.watermark_pane.text.colour.choose(QColor())

        assert "Everything saved" in window._dirty_label.text()

    def test_styling_the_text_chooses_text(self, tmp_path):
        setup_desktop.save_watermark_kind("image", tmp_path)
        window = self._window(tmp_path)

        window.watermark_pane.text.colour.swatches[4].click()

        assert window.watermark_pane.kind.cards["text"].isChecked()

    def test_a_kept_font_this_machine_lacks_is_still_offered(self, tmp_path):
        setup_desktop.save_watermark_font("No Such Family 9", tmp_path)

        window = self._window(tmp_path)

        assert window.watermark_pane.text.font.currentData() == "No Such Family 9"

    def test_the_preview_shows_the_chosen_colour(self, tmp_path):
        window = self._window(tmp_path)
        window.watermark_pane.text.field.setText("ACME")

        window.watermark_pane.text.colour.choose(QColor(255, 0, 0))

        image = window.watermark_pane.text.preview.pixmap().toImage()
        reds = sum(
            1
            for x in range(image.width())
            for y in range(image.height())
            if (c := image.pixelColor(x, y)).red() > 200 and c.green() < 60 and c.blue() < 60
        )
        assert reds > 10

    def test_the_preview_fits_the_page(self, tmp_path):
        window = self._window(tmp_path)
        label = window.watermark_pane.text.preview

        label.grab()  # lays out and resizes a window never shown

        pixmap = label.pixmap()
        assert round(pixmap.width() / pixmap.devicePixelRatio()) == label.width()


class TestTheTrayPage:
    @pytest.fixture
    def login(self, monkeypatch):
        """A login entry that only exists here."""
        state = SimpleNamespace(on=True, works=True, set=[])

        def set_start_at_login(enabled):
            state.set.append(enabled)
            state.on = enabled if state.works else state.on
            return state.works

        monkeypatch.setattr(platform.current, "starts_at_login", lambda: state.on)
        monkeypatch.setattr(platform.current, "set_start_at_login", set_start_at_login)
        return state

    def test_every_toggle_on_it_does_something(self):
        # "Shutter sound" and "Save at native resolution" were here for a
        # year and nothing read either.
        assert [row[0] for row in tokens.TRAY_TOGGLES] == ["startup", "tray", "recent"]

    @pytest.mark.parametrize("on", [True, False])
    def test_start_with_the_session_shows_what_is_true(self, tmp_path, login, on):
        login.on = on
        window = SettingsWindow(config_dir=tmp_path)

        assert window.tray_pane.rows["startup"].switch.isChecked() is on

    def test_turning_it_off_takes_the_entry_away_and_is_remembered(self, tmp_path, login):
        window = SettingsWindow(config_dir=tmp_path)
        window.tray_pane.rows["startup"].switch.setChecked(False)

        window._save()

        assert login.set == [False]
        assert setup_desktop.load_tray_toggles(tmp_path)["startup"] is False

    def test_another_toggle_leaves_a_missing_entry_alone(self, tmp_path, login):
        # Missing because nothing was ever set up, perhaps: not the user
        # asking for --setup to stop writing it.
        login.on = False
        window = SettingsWindow(config_dir=tmp_path)
        window.tray_pane.rows["tray"].switch.setChecked(False)

        window._save()

        assert login.set == []
        assert setup_desktop.load_tray_toggles(tmp_path) == {
            "startup": True, "tray": False, "recent": True,
        }

    def test_one_that_cannot_be_changed_says_so_and_stays_unsaved(
        self, tmp_path, login, monkeypatch
    ):
        login.works = False
        warned = []
        monkeypatch.setattr(QMessageBox, "warning", lambda *args: warned.append(args[2]))
        window = SettingsWindow(config_dir=tmp_path)
        window.tray_pane.rows["startup"].switch.setChecked(False)

        window._save()

        assert warned == ["Snipux could not change whether it starts with the session."]
        assert window.changes.dirty is True


class TestTheCursorSwitchIsHonestAboutThePlatform:
    """It was a plain switch everywhere and only ever reached GNOME: on
    Windows it moved, saved, and changed nothing about the recording. The
    row's own flag (chooser) is greyed with a reason there, and this has
    to say the same thing or the two surfaces disagree.
    """

    def test_it_is_live_where_the_platform_can_honour_it(self, tmp_path, monkeypatch):
        monkeypatch.setattr(platform.current, "records_cursor", lambda: True)

        window = SettingsWindow(config_dir=tmp_path)

        assert window.saving_pane.draw_cursor.switch.isEnabled()

    def test_it_is_greyed_where_it_cannot(self, tmp_path, monkeypatch):
        monkeypatch.setattr(platform.current, "records_cursor", lambda: False)
        monkeypatch.setattr(
            platform.current,
            "cursor_toggle_unavailable_reason",
            lambda: "Windows records whatever the capture shows",
        )

        window = SettingsWindow(config_dir=tmp_path)

        assert not window.saving_pane.draw_cursor.switch.isEnabled()
