"""The editor read into nodes for the page, and its answers done to it."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication

from review_support import make_image, qapp  # noqa: F401
from snipux.editor import EditorWindow
from snipux.review import ReviewWindow
from snipux.webui.mirror import Mirror


@pytest.fixture
def window(tmp_path):
    path = tmp_path / "one.png"
    make_image().save(str(path))
    made = EditorWindow(recent=lambda: [path])
    yield made
    for page in made.pages:
        page.discard_unsaved_work()
    made.close()


@pytest.fixture
def page(window):
    made = ReviewWindow(make_image())
    window.add(made)
    return made


def _over(mirror) -> dict[str, dict]:
    canvas = mirror.describe()["page"]["body"]
    assert canvas["kind"] == "canvas"
    return {node["kind"]: node for node in canvas["children"]}


class TestTheStrip:
    def test_a_recent_file_opens_when_pressed(self, window):
        mirror = Mirror(window)
        recent = mirror.describe()["strip"]["recent"]
        assert [file["name"] for file in recent] == ["one.png"]

        mirror.act(recent[0]["id"], "press", None)
        QApplication.processEvents()

        assert window.current_page.document_path.name == "one.png"

    def test_the_page_on_show_is_the_current_file(self, window, page):
        strip = Mirror(window).describe()["strip"]

        assert strip["current"] == strip["opened"][0]["id"]
        assert strip["opened"][0]["closable"]

    def test_a_filter_and_a_view_can_be_picked(self, window):
        mirror = Mirror(window)
        strip = mirror.describe()["strip"]

        mirror.act(strip["id"], "filter", strip["filters"][1]["value"])
        mirror.act(strip["id"], "view", "grid")

        assert window.sidebar.filtered == strip["filters"][1]["value"]
        assert window.sidebar.view == "grid"


class TestAPicture:
    def test_the_tools_lie_over_a_hole_for_the_canvas(self, window, page):
        mirror = Mirror(window)

        assert "rail" in _over(mirror)
        assert mirror.holes[0].size() == page._canvas.size()
        assert {page._bar, page._zoom_badge} <= set(mirror.unseen)

    def test_the_footer_says_where_the_picture_goes(self, window, page, tmp_path):
        page.save_as(tmp_path / "shot.png")
        assert Mirror(window).node(page.status)["state"] == "done"

        page._on_edited()
        told = Mirror(window).node(page.status)

        assert (told["state"], told["changed"]) == ("ready", "Unsaved changes")
        assert told["place"] == tmp_path.name
        assert told["path"].endswith(page.document_path.name)

    def test_a_tool_is_picked_and_its_options_are_told(self, window, page):
        mirror = Mirror(window)
        tools = _over(mirror)["rail"]["groups"][0]
        mirror.act(tools[3]["id"], "press", None)

        options = _over(mirror)["toolOptions"]

        assert page._bar.active_tool == "rect"
        assert {"shapeRow", "colourRow", "sizeRow"} <= {row["kind"] for row in options["rows"]}

    def test_every_tool_tells_what_it_offers(self, window, page):
        mirror = Mirror(window)
        modes = []
        for tool in _over(mirror)["rail"]["groups"][0]:
            mirror.act(tool["id"], "press", None)
            options = _over(mirror).get("toolOptions", {"rows": []})
            modes += [row for row in options["rows"] if row["kind"] == "modeRow"]

        assert modes
        for row in modes:
            assert row["value"] in [choice["value"] for choice in row["choices"]]

    def test_a_colour_of_the_options_is_the_next_marks(self, window, page):
        page._on_tool_requested("rect", True)
        mirror = Mirror(window)
        rows = {row["kind"]: row for row in _over(mirror)["toolOptions"]["rows"]}
        other = next(colour for colour in rows["colourRow"]["colours"] if not colour["on"])

        mirror.act(other["id"], "press", None)

        assert page.styling.popover.state.colour == other["value"]

    def test_more_ways_to_save_are_told_as_a_menu(self, window, page):
        footer = Mirror(window).describe()["page"]["footer"]
        splits = [
            node for row in footer["children"] for node in row.get("children", [])
            if node["kind"] == "split"
        ]

        assert [action["label"] for action in splits[-1]["menu"]][0] == "Save As…"
        assert splits[0]["menu"] is None


class _Drawing:
    is_drawing = True

    def refresh(self) -> None:
        pass


class TestItsSettings:
    def _opened(self, window) -> Mirror:
        window.entis = _Drawing()
        window.sidebar.header.settings_button.click()
        return Mirror(window)

    def test_they_open_in_the_editor(self, window):
        asked = []
        window.settingsWanted.connect(lambda: asked.append(True))

        panel = self._opened(window).describe()["settings"]

        assert panel["page"]["kind"] == "page" and not asked

    def test_what_is_changed_there_is_told(self, window):
        saved = []
        window.settingSaved.connect(saved.append)
        self._opened(window)

        window.settings.page.format.buttons["gif"].click()

        assert saved == ["export_format"]

    def test_they_go_away(self, window):
        mirror = self._opened(window)

        mirror.act(mirror.describe()["settings"]["id"], "shut", None)

        assert window.settings is None and mirror.describe()["settings"] is None

    def test_all_of_them_are_another_window(self, window):
        asked = []
        window.settingsWanted.connect(lambda: asked.append(True))
        mirror = self._opened(window)

        mirror.act(mirror.describe()["settings"]["all"]["id"], "press", None)

        assert asked and window.settings is None

    def test_without_a_page_to_draw_them_it_is_that_window_at_once(self, window):
        asked = []
        window.settingsWanted.connect(lambda: asked.append(True))

        window.sidebar.header.settings_button.click()

        assert asked and window.settings is None
