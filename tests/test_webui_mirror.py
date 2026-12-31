"""Windows read into nodes for the page, and its answers done to the widgets."""

from __future__ import annotations

import json

import pytest
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSlider,
    QVBoxLayout, QWidget,
)

from snipux.design import icon
from snipux.settings import SettingsWindow
from snipux.webui.mirror import Mirror


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    made = QWidget()
    QVBoxLayout(made)
    yield made
    made.deleteLater()


def _all(node) -> list[dict]:
    """`node` and every node under it, wherever its describer put them."""
    if isinstance(node, list):
        return [found for each in node for found in _all(each)]
    if not isinstance(node, dict):
        return []
    return [node] + [found for each in node.values() for found in _all(each)]


def _kinds(mirror) -> dict[str, dict]:
    return {node["kind"]: node for node in _all(mirror.describe()) if "kind" in node}


class TestReading:
    def test_what_is_laid_out_is_told_in_order(self, window):
        for text in ("one", "two"):
            window.layout().addWidget(QLabel(text))

        root = Mirror(window).describe()

        assert root["kind"] == "column"
        assert [child["text"] for child in root["children"]] == ["one", "two"]

    def test_what_is_hidden_is_left_out(self, window):
        gone = QLabel("gone")
        window.layout().addWidget(gone)
        gone.hide()

        assert Mirror(window).describe()["children"] == []

    def test_a_grid_says_where_each_cell_goes(self, qapp):
        window = QWidget()
        grid = QGridLayout(window)
        grid.setColumnMinimumWidth(0, 40)
        grid.addWidget(QLabel("wide"), 1, 0, 1, 2)

        root = Mirror(window).describe()

        assert root["children"][0]["cell"] == [1, 0, 1, 2]
        assert root["columns"][0] == [40, 0]

    def test_a_stretch_grows_and_a_gap_does_not(self, window):
        row = QHBoxLayout()
        row.addStretch()
        row.addSpacing(8)
        row.addWidget(QLabel("end"))
        window.layout().addLayout(row)

        stretch, gap, _label = Mirror(window).describe()["children"][0]["children"]

        assert stretch["grow"] == 1
        assert gap["size"] == 8

    def test_a_design_icon_goes_by_its_name(self, window):
        button = QPushButton()
        button.setIcon(icon("copy", "#fff"))
        window.layout().addWidget(button)

        assert _kinds(Mirror(window))["button"]["icon"] == "copy"

    def test_a_widget_nobody_describes_is_sent_as_it_paints_itself(self, window):
        class Drawn(QWidget):
            pass

        window.layout().addWidget(Drawn())
        mirror = Mirror(window)

        name = _kinds(mirror)["picture"]["picture"]

        assert mirror.pictures.take_fresh()[name].startswith("data:image/png;base64,")
        assert mirror.pictures.take_fresh() == {}


class TestActing:
    def _only(self, window, widget) -> tuple[Mirror, str]:
        window.layout().addWidget(widget)
        mirror = Mirror(window)
        return mirror, mirror.describe()["children"][0]["id"]

    def test_a_press_is_a_click(self, window):
        box = QCheckBox("on")
        mirror, name = self._only(window, box)

        mirror.act(name, "press", None)

        assert box.isChecked()

    def test_typing_counts_as_the_users(self, window):
        field = QLineEdit()
        heard = []
        field.textEdited.connect(heard.append)
        mirror, name = self._only(window, field)

        mirror.act(name, "type", "héllo")

        assert heard == ["héllo"]
        assert field.text() == "héllo"

    def test_a_choice_and_an_amount(self, window):
        choice, amount = QComboBox(), QSlider()
        choice.addItems(["a", "b"])
        mirror, name = self._only(window, choice)
        mirror.act(name, "pick", 1)
        assert choice.currentText() == "b"

        window.layout().addWidget(amount)
        mirror.act(mirror.describe()["children"][1]["id"], "slide", 40)
        assert amount.value() == 40

    def test_what_is_off_or_gone_is_left_alone(self, window):
        box = QCheckBox()
        mirror, name = self._only(window, box)
        box.setEnabled(False)

        mirror.act(name, "press", None)
        mirror.act("0", "press", None)
        mirror.act(name, "nonsense", None)

        assert not box.isChecked()


class TestSettings:
    @pytest.fixture
    def settings(self, qapp, tmp_path):
        made = SettingsWindow(config_dir=tmp_path)
        yield made
        made.close()

    def test_every_page_can_be_told_and_has_its_settings(self, settings):
        mirror = Mirror(settings)
        for page in settings.pages:
            settings.show_page(page)
            root = mirror.describe()

            assert json.dumps(root)
            assert root["showing"] == page
            shown = {node.get("kind") for node in _all(root["page"])}
            assert shown & {"setting", "card", "shortcut", "entries", "aiTools"}, page

    def test_the_page_can_set_the_watermark(self, settings):
        settings.show_page("markup")
        mirror = Mirror(settings)
        mark = next(n for n in _all(mirror.describe()) if n.get("kind") == "watermark")

        mirror.act(mark["id"], "colour", "#ff0000")
        mirror.act(mark["id"], "boxed", None)
        after = next(n for n in _all(mirror.describe()) if n.get("kind") == "watermark")

        assert after["colour"] == "#ff0000"
        assert after["boxed"] is not mark["boxed"]

    def test_the_page_can_add_to_the_hide_list_and_take_away(self, settings):
        settings.show_page("privacy")
        mirror = Mirror(settings)

        def words():
            return next(n for n in _all(mirror.describe()) if n.get("kind") == "entries")

        mirror.act(words()["id"], "add", ["Falcon"])
        assert words()["entries"] == ["Falcon"]

        mirror.act(words()["id"], "remove", ["Falcon"])
        assert words()["entries"] == []

    def test_a_saving_card_says_the_next_name(self, settings):
        settings.show_page("screenshots")
        saving = next(n for n in _all(Mirror(settings).describe()) if n.get("kind") == "saving")

        assert saving["ending"] == ".png"
        assert saving["next"].endswith(".png")
        assert {"%Y", "%m", "%d"} <= {part["token"] for part in saving["parts"]}

    def test_nothing_but_a_preview_or_a_glyph_is_sent_as_a_picture(self, settings):
        mirror = Mirror(settings)
        for page in settings.pages:
            settings.show_page(page)
            pictures = [
                node for node in _all(mirror.describe()["page"])
                if node.get("kind") == "picture" and node["size"][0] > 24
            ]
            assert all(node["name"].startswith("Preview") for node in pictures), page

    def test_the_page_can_press_a_sidebar_row(self, settings):
        mirror = Mirror(settings)
        rows = mirror.describe()["sidebar"]["rows"]

        mirror.act(rows[-1]["id"], "press", None)

        assert settings.current_page == rows[-1]["page"]
