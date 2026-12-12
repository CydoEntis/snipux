"""`tools/list`, `list_screens`, `list_windows` and `take_screenshot`, against
a desktop of two fake screens: a 1.0 one at the left and a 2.0 one beside it."""

from __future__ import annotations

import json
import re

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage

from mcp_support import (  # noqa: F401 - qapp and two_screens are fixtures
    FakeWindows, call, picture_in, qapp, tools, two_screens, words_in,
)
from snipux import config


class TestTheList:
    def test_every_tool_has_a_name_a_description_and_an_object_schema(self):
        for spec in tools().specs():
            assert re.fullmatch(r"[a-z]+(_[a-z]+)*", spec["name"])
            assert len(spec["description"]) > 40
            assert spec["inputSchema"]["type"] == "object"
            assert json.loads(json.dumps(spec)) == spec

    def test_it_offers_what_snipux_can_do(self):
        names = [spec["name"] for spec in tools().specs()]

        assert names == [
            "list_screens", "list_windows", "take_screenshot", "ask_user_to_snip",
            "beautify_image", "annotate_image", "read_text", "start_recording",
            "stop_recording", "record_screen", "trim_recording", "cut_silence",
            "export_recording", "copy_to_clipboard", "open_in_editor",
        ]

    def test_every_screen_position_says_which_space_it_is_in(self):
        for spec in tools().specs():
            if "screen" in spec["inputSchema"]["properties"]:
                assert "virtual-desktop" in spec["description"]

    def test_the_backgrounds_are_spelled_out(self):
        beautify = next(spec for spec in tools().specs() if spec["name"] == "beautify_image")

        assert "sea" in beautify["inputSchema"]["properties"]["background"]["enum"]


class TestScreensAndWindows:
    def test_each_screen_is_where_it_is_logically_with_its_scale(self, two_screens):
        listing = json.loads(words_in(call(tools(), "list_screens")))

        assert listing["desktop"] == {"x": 0, "y": 0, "width": 800, "height": 300}
        assert [(screen["index"], screen["name"], screen["x"], screen["scale"])
                for screen in listing["screens"]] == [(0, "LEFT", 0, 1.0), (1, "RIGHT", 400, 2.0)]

    def test_windows_are_listed_by_title_and_rect(self):
        windows = FakeWindows([("Notes", QRectF(10, 20, 300, 200))])

        listing = json.loads(words_in(call(tools(windows=windows), "list_windows")))

        assert listing == {
            "windows": [{"title": "Notes", "x": 10, "y": 20, "width": 300, "height": 200}]
        }

    def test_a_desktop_that_cannot_say_where_windows_are_says_so(self):
        result = call(tools(windows=FakeWindows([], available=False)), "list_windows")

        assert result["isError"] is False
        assert "Wayland" in words_in(result)


class TestTakingAScreenshot:
    def test_the_whole_desktop_is_saved_where_snips_go_at_full_size(self, two_screens):
        result = call(tools(), "take_screenshot", max_width=4000)

        saved = next(config.load_save_folder().iterdir())
        assert result["isError"] is False
        assert str(saved) in words_in(result)
        assert picture_in(result).width() == 1600
        assert saved.suffix == ".png"

    def test_a_region_is_logical_and_comes_back_in_the_screens_pixels(self, two_screens):
        # Logical 400-500 is the 2.0 screen's first hundred pixels across.
        result = call(
            tools(), "take_screenshot",
            region={"x": 400, "y": 0, "width": 100, "height": 50},
        )

        picture = picture_in(result)
        assert (picture.width(), picture.height()) == (200, 100)
        assert picture.pixelColor(0, 0).red() == 400 // 4
        assert picture.pixelColor(199, 0).red() == 499 // 4

    def test_a_screen_by_its_index(self, two_screens):
        picture = picture_in(call(tools(), "take_screenshot", screen=1, max_width=4000))

        assert picture.width() == 800
        assert picture.pixelColor(0, 0).red() == 400 // 4

    def test_a_window_by_part_of_its_title(self, two_screens):
        windows = FakeWindows([
            ("Terminal", QRectF(0, 0, 50, 50)), ("Release notes - Editor", QRectF(40, 0, 80, 60)),
        ])

        result = call(tools(windows=windows), "take_screenshot", window="release NOTES")

        assert "Release notes" in words_in(result)
        assert picture_in(result).width() == 160
        assert picture_in(result).pixelColor(0, 0).red() == 40 // 4

    def test_a_window_that_is_not_there_names_those_that_are(self, two_screens):
        windows = FakeWindows([("Terminal", QRectF(0, 0, 50, 50))])

        result = call(tools(windows=windows), "take_screenshot", window="Browser")

        assert result["isError"] is True
        assert "Terminal" in words_in(result)

    def test_a_window_where_windows_cannot_be_seen_says_what_to_use(self, two_screens):
        result = call(tools(), "take_screenshot", window="Browser")

        assert result["isError"] is True
        assert "'region'" in words_in(result)

    def test_a_region_half_off_the_desktop_is_cut_to_what_is_on_it(self, two_screens):
        result = call(
            tools(), "take_screenshot",
            region={"x": -50, "y": 0, "width": 100, "height": 20},
        )

        # 50 logical pixels on the desktop, in a frame at 2.0.
        assert picture_in(result).width() == 100

    def test_a_region_off_the_desktop_is_refused_before_anything_is_grabbed(self, two_screens):
        result = call(
            tools(), "take_screenshot",
            region={"x": 5000, "y": 0, "width": 100, "height": 20},
        )

        assert result["isError"] is True
        assert "off the desktop" in words_in(result)
        assert not config.load_save_folder().exists()

    @pytest.mark.parametrize(
        "arguments",
        [
            {"screen": 2},
            {"screen": 0, "region": {"x": 0, "y": 0, "width": 1, "height": 1}},
            {"region": {"x": 0, "y": 0, "width": 0, "height": 10}},
            {"region": [0, 0, 10, 10]},
            {"save_path": "/tmp/shot.gif"},
            {"beautify": {"background": "tartan"}},
            {"max_width": 10},
        ],
    )
    def test_a_mistake_is_a_sentence(self, two_screens, arguments):
        result = call(tools(), "take_screenshot", **arguments)

        assert result["isError"] is True
        assert words_in(result).endswith(".")

    def test_it_is_written_where_save_path_says(self, two_screens, tmp_path):
        target = tmp_path / "deep" / "shot.jpg"

        result = call(tools(), "take_screenshot", screen=0, save_path=str(target))

        assert target.read_bytes()[:2] == b"\xff\xd8"
        assert str(target) in words_in(result)

    def test_the_reply_is_scaled_down_and_the_file_is_not(self, two_screens, tmp_path):
        target = tmp_path / "shot.png"

        result = call(tools(), "take_screenshot", save_path=str(target), max_width=400)

        assert picture_in(result).width() == 400
        assert "scaled down" in words_in(result)
        assert QImage(str(target)).width() == 1600

    def test_beautify_puts_it_on_a_backdrop(self, two_screens):
        result = call(
            tools(), "take_screenshot", screen=0,
            beautify={"background": "paper", "padding": 20, "shadow": False},
        )

        # The fake frame is all at 2.0, the left screen too: 800 pixels.
        picture = picture_in(result)
        assert picture.width() == 800 + 2 * 20
        assert picture.pixelColor(2, 2).name() == "#eceef1"
        assert "'paper'" in words_in(result)
