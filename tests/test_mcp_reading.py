"""`read_text`, against a recogniser that hands back the words it was given."""

from __future__ import annotations

import json

from mcp_support import (  # noqa: F401 - qapp and two_screens are fixtures
    FakeSystem, call, qapp, solid_picture, tools, two_screens, word, words_in,
)
from snipux.sensitive import RecognitionFailed

LINES = [[word("Total", 10, 20), word("42", 60, 20, 20)], [word("Paid", 10, 40)]]


class TestReadingText:
    def test_a_picture_is_read_a_line_at_a_time(self, tmp_path):
        source = solid_picture(tmp_path / "bill.png")

        result = call(tools(system=FakeSystem(words=LINES)), "read_text", path=str(source))

        assert result["isError"] is False
        assert result["content"][0]["text"] == "Total 42\nPaid"

    def test_positions_in_a_picture_are_its_own_pixels(self, tmp_path):
        source = solid_picture(tmp_path / "bill.png")

        result = call(
            tools(system=FakeSystem(words=LINES)), "read_text",
            path=str(source), include_positions=True,
        )

        placed = json.loads(result["content"][1]["text"])
        assert placed["positions_in"] == "picture pixels"
        assert placed["lines"][0] == {
            "text": "Total 42", "x": 10, "y": 20, "width": 70, "height": 10,
        }

    def test_positions_on_the_screen_are_logical_desktop_pixels(self, two_screens):
        system = FakeSystem(words=[[word("Hi", 20, 10, 40, 20)]])

        result = call(
            tools(system=system), "read_text",
            region={"x": 400, "y": 100, "width": 100, "height": 50}, include_positions=True,
        )

        # The region is on the 2.0 screen: 200x100 pixels were read.
        assert system.read_images[0].width() == 200
        placed = json.loads(result["content"][1]["text"])
        assert placed["lines"][0] == {"text": "Hi", "x": 410, "y": 105, "width": 20, "height": 10}

    def test_nothing_to_read_says_so(self, tmp_path):
        source = solid_picture(tmp_path / "blank.png")

        result = call(tools(), "read_text", path=str(source))

        assert result["isError"] is False
        assert "No text was found" in words_in(result)

    def test_no_recogniser_is_a_sentence_with_the_reason(self, tmp_path):
        source = solid_picture(tmp_path / "bill.png")

        result = call(tools(system=FakeSystem(reads=False)), "read_text", path=str(source))

        assert result["isError"] is True
        assert "Install tesseract" in words_in(result)

    def test_a_recogniser_that_fails_says_so(self, tmp_path):
        system = FakeSystem()
        system.recognize_text = lambda image: (_ for _ in ()).throw(RecognitionFailed("crashed"))
        source = solid_picture(tmp_path / "bill.png")

        result = call(tools(system=system), "read_text", path=str(source))

        assert result["isError"] is True
        assert "crashed" in words_in(result)

    def test_a_path_and_a_region_at_once_is_refused(self, tmp_path):
        source = solid_picture(tmp_path / "bill.png")

        result = call(
            tools(), "read_text", path=str(source),
            region={"x": 0, "y": 0, "width": 10, "height": 10},
        )

        assert result["isError"] is True
