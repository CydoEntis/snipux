"""The components the pages of Settings are built from."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QColor, QFocusEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from snipux.design import theme
from snipux.settings import kit


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def _heard(control) -> list:
    heard: list = []
    control.changed.connect(heard.append)
    return heard


class TestToggle:
    def test_a_click_flips_it_and_says_so(self):
        toggle = kit.Toggle(False)
        heard = _heard(toggle)

        toggle.click()

        assert toggle.value() is True
        assert heard == [True]

    def test_setting_it_says_nothing(self):
        toggle = kit.Toggle(False)
        heard = _heard(toggle)

        toggle.set_value(True)

        assert toggle.value() is True
        assert heard == []

    def test_on_is_drawn_in_the_accent_as_it_is_now(self):
        toggle = kit.Toggle(True)
        try:
            theme.apply("#6aa8ff")

            shown = toggle.grab().toImage()

            scale = shown.devicePixelRatio()
            assert shown.pixelColor(int(10 * scale), int(18 * scale)) == QColor("#6aa8ff")
        finally:
            theme.apply(None)


class TestToggleRow:
    def test_clicking_the_words_flips_the_toggle(self):
        row = kit.ToggleRow("Show a tray icon", "In the panel.", False)
        row.resize(600, 70)
        heard = _heard(row)

        QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=QPoint(30, 20))

        assert row.value() is True
        assert heard == [True]

    def test_a_disabled_row_cannot_be_flipped(self):
        row = kit.ToggleRow("Recent saves", "", False)
        row.resize(600, 70)
        row.setEnabled(False)

        QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=QPoint(30, 20))

        assert row.value() is False
        assert not row.toggle.isEnabled()

    def test_the_toggle_is_called_what_the_row_is(self):
        row = kit.ToggleRow("Show a tray icon", "In the panel.")

        assert row.toggle.accessibleName() == "Show a tray icon"
        assert row.toggle.accessibleDescription() == "In the panel."


class TestSettingRow:
    def test_the_control_drops_below_the_words_when_there_is_no_room(self):
        control = kit.Segmented([(n, f"Choice number {n}") for n in range(4)], 0)
        row = kit.SettingRow("Frame rate", "Higher is smoother.", control)
        row.show()
        wanted = control.sizeHint().width()

        row.resize(wanted + 600, 140)
        QApplication.processEvents()
        beside = control.geometry().left()
        row.resize(wanted + 80, 140)
        QApplication.processEvents()

        assert beside > 200
        assert control.geometry().left() < 40


@pytest.mark.parametrize("kind", [kit.Segmented, kit.OptionList])
class TestChoices:
    def _control(self, kind):
        options = [("copy", "Copy"), ("save", "Save")]
        if kind is kit.OptionList:
            options = [(value, name, "What it does.") for value, name in options]
        return kind(options, "copy")

    def test_choosing_another_says_which(self, kind):
        control = self._control(kind)
        heard = _heard(control)

        control.buttons["save"].click()

        assert control.value() == "save"
        assert heard == ["save"]

    def test_choosing_the_same_one_says_nothing(self, kind):
        control = self._control(kind)
        heard = _heard(control)

        control.buttons["copy"].click()

        assert heard == []

    def test_setting_it_says_nothing(self, kind):
        control = self._control(kind)
        heard = _heard(control)

        control.set_value("save")

        assert control.buttons["save"].isChecked()
        assert heard == []


def test_picture_cards_choose_and_draw():
    drawn = []
    cards = kit.PictureCards(
        [(name, name, "", lambda painter, rect: drawn.append(rect)) for name in ("a", "b")], "a"
    )
    heard = _heard(cards)

    cards.buttons["b"].click()
    cards.resize(500, 180)
    cards.grab()

    assert heard == ["b"]
    assert len(drawn) >= 2


class TestSwatches:
    OPTIONS = [("red", "Red", "#ef4444"), ("any", "Match my desktop", None)]

    def test_choosing_says_which(self):
        swatches = kit.Swatches(self.OPTIONS, "red")
        heard = _heard(swatches)

        swatches.buttons["any"].click()

        assert heard == ["any"]
        assert swatches.buttons["any"].accessibleName() == "Match my desktop"

    def test_a_value_with_no_swatch_selects_none(self):
        swatches = kit.Swatches(self.OPTIONS, "#123456")

        assert not any(button.isChecked() for button in swatches.buttons.values())
        assert swatches.value() == "#123456"


def test_a_dropdown_says_what_was_picked():
    dropdown = kit.Dropdown([(1, "One"), (2, "Two")], 1)
    heard = _heard(dropdown)

    dropdown.set_value(2)
    dropdown.activated.emit(1)

    assert heard == [2]


def test_a_slider_says_nothing_when_set_and_shows_its_value():
    slider = kit.Slider(1, 24, 5)
    heard = _heard(slider)

    slider.set_value(8)
    slider.track.setValue(12)

    assert heard == [12]
    assert slider.readout.text() == "12 px"


def test_keys_are_drawn_as_they_are_printed():
    combo = kit.KeyCombo("Control+Alt+S")

    assert [cap.text() for cap in combo.findChildren(kit.Keycap)] == ["Ctrl", "Alt", "S"]

    combo.set_keys(None)

    assert combo.findChildren(kit.Keycap) == []


def test_a_removable_tag_says_which_entry():
    tag = kit.Tag("ACME", removable=True)
    heard = []
    tag.removed.connect(heard.append)

    tag.remove_button.click()

    assert heard == ["ACME"]


def test_a_tag_shows_an_entry_as_text_not_markup():
    tag = kit.Tag("<b>Acme</b>")
    words = tag.findChild(QLabel)

    assert words.textFormat() == Qt.TextFormat.PlainText


class TestSavingBlock:
    def _block(self, tmp_path):
        return kit.SavingBlock(tmp_path, "Shot %Y", "png", dialog_title="Save to")

    def test_previews_the_path_with_its_extension(self, tmp_path):
        block = self._block(tmp_path)

        assert block.preview.text().startswith(str(tmp_path))
        assert block.preview.text().endswith(".png")

        block.set_extension("gif")

        assert block.preview.text().endswith(".gif")

    def test_a_chip_adds_its_token_and_says_so(self, tmp_path):
        block = self._block(tmp_path)
        heard = []
        block.pattern_changed.connect(heard.append)

        block.chips[1].click()

        assert heard == ["Shot %Y%m"]

    def test_an_empty_name_is_asked_for(self, tmp_path):
        block = self._block(tmp_path)

        block.filename.clear()
        block.filename.textEdited.emit("")

        assert block.preview.text() == "Give the file a name."

    def test_a_chosen_folder_is_reported(self, tmp_path, monkeypatch):
        from PySide6.QtWidgets import QFileDialog

        monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: "/somewhere")
        block = self._block(tmp_path)
        heard = []
        block.folder_changed.connect(heard.append)

        block.choose.click()

        assert heard == ["/somewhere"]
        assert block.folder.text() == "/somewhere"


def test_a_ring_shows_for_the_keyboard_and_not_for_a_click():
    button = kit.Button("Change")

    def focus(kind, reason):
        QApplication.sendEvent(button, QFocusEvent(kind, reason))
        return button.keyboard_focus

    assert focus(QEvent.Type.FocusIn, Qt.FocusReason.TabFocusReason) is True
    assert focus(QEvent.Type.FocusOut, Qt.FocusReason.TabFocusReason) is False
    assert focus(QEvent.Type.FocusIn, Qt.FocusReason.MouseFocusReason) is False
