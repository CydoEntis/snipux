"""`beautify_image` and `annotate_image`: pictures on disk in, pictures out."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QImage

from mcp_support import call, picture_in, qapp, solid_picture, tools, words_in  # noqa: F401
from snipux import config
from snipux.backdrop import Backdrop


class TestBeautifying:
    def test_it_writes_a_new_picture_beside_the_old_one(self, tmp_path):
        source = solid_picture(tmp_path / "shot.png", colour="#336699")

        result = call(
            tools(), "beautify_image", path=str(source),
            background="paper", padding=30, corner_radius=0, shadow=False,
        )

        written = QImage(str(tmp_path / "shot beautified.png"))
        assert result["isError"] is False
        assert (written.width(), written.height()) == (260, 160)
        assert written.pixelColor(5, 5).name() == "#eceef1"
        assert written.pixelColor(130, 80).name() == "#336699"
        assert picture_in(result).size() == written.size()

    def test_a_second_one_does_not_replace_the_first(self, tmp_path):
        source = solid_picture(tmp_path / "shot.png")

        call(tools(), "beautify_image", path=str(source))
        result = call(tools(), "beautify_image", path=str(source))

        assert (tmp_path / "shot beautified (2).png").is_file()
        assert "shot beautified (2).png" in words_in(result)

    def test_what_is_left_out_is_the_users_own_backdrop(self, tmp_path):
        config.save_backdrop(Backdrop(ground="charcoal", padding=10, rounding=0, shadow=False))
        source = solid_picture(tmp_path / "shot.png")

        result = call(tools(), "beautify_image", path=str(source))

        assert picture_in(result).width() == 220
        assert picture_in(result).pixelColor(2, 2).name() == "#26282d"

    @pytest.mark.parametrize(
        "arguments",
        [{"background": "tartan"}, {"padding": 500}, {"corner_radius": -1}, {"shadow": "yes"}],
    )
    def test_an_option_out_of_range_is_a_sentence(self, tmp_path, arguments):
        source = solid_picture(tmp_path / "shot.png")

        result = call(tools(), "beautify_image", path=str(source), **arguments)

        assert result["isError"] is True
        assert not (tmp_path / "shot beautified.png").exists()

    def test_a_file_that_is_not_a_picture_says_so(self, tmp_path):
        (tmp_path / "notes.txt").write_text("hello")

        result = call(tools(), "beautify_image", path=str(tmp_path / "notes.txt"))

        assert result["isError"] is True
        assert "not a picture" in words_in(result)

    def test_a_file_that_is_not_there_says_so(self, tmp_path):
        result = call(tools(), "beautify_image", path=str(tmp_path / "gone.png"))

        assert result["isError"] is True
        assert "no file" in words_in(result)


def _annotated(tmp_path, *marks, **more) -> tuple[dict, QImage]:
    source = solid_picture(tmp_path / "shot.png", width=300, height=200)
    result = call(tools(), "annotate_image", path=str(source), marks=list(marks), **more)
    return result, QImage(str(tmp_path / "shot annotated.png"))


class TestAnnotating:
    def test_a_box_is_drawn_where_its_pixels_say(self, tmp_path):
        result, image = _annotated(
            tmp_path,
            {"type": "rectangle", "x": 50, "y": 40, "width": 100, "height": 60,
             "color": "#0000ff", "thickness": 4},
        )

        assert result["isError"] is False
        assert image.pixelColor(50, 70).name() == "#0000ff"
        assert image.pixelColor(100, 70).name() == "#ffffff"

    def test_redaction_is_solid_black(self, tmp_path):
        _result, image = _annotated(
            tmp_path, {"type": "redact", "x": 10, "y": 10, "width": 40, "height": 20}
        )

        assert image.pixelColor(30, 20).name() == "#000000"
        assert image.pixelColor(60, 20).name() == "#ffffff"

    def test_a_mark_is_red_unless_told(self, tmp_path):
        _result, image = _annotated(
            tmp_path, {"type": "line", "from": [0, 100], "to": [300, 100], "thickness": 6}
        )

        assert image.pixelColor(150, 100).name() == "#ef4444"

    def test_every_kind_of_mark_draws(self, tmp_path):
        result, image = _annotated(
            tmp_path,
            {"type": "arrow", "from": [10, 10], "to": [100, 100], "both_ends": True},
            {"type": "ellipse", "x": 10, "y": 10, "width": 50, "height": 30, "fill": "both"},
            {"type": "text", "x": 120, "y": 20, "text": "Look", "size": 18},
            {"type": "callout", "from": [200, 150], "to": [150, 60], "text": "Here"},
            {"type": "highlight", "x": 10, "y": 150, "width": 100, "height": 20},
            {"type": "blur", "x": 0, "y": 0, "width": 30, "height": 30, "strength": 4},
            {"type": "pixelate", "x": 30, "y": 0, "width": 30, "height": 30},
            {"type": "step", "x": 250, "y": 30},
            {"type": "step", "x": 280, "y": 30},
            {"type": "spotlight", "x": 100, "y": 100, "width": 50, "height": 50, "dim": 0.5},
        )

        assert result["isError"] is False
        assert "10 marks" in words_in(result)
        # Outside the spotlight the white is dimmed; inside it is not.
        assert image.pixelColor(290, 190).lightness() < 200
        assert image.pixelColor(125, 125).name() == "#ffffff"

    @pytest.mark.parametrize(
        "mark, named",
        [
            ({"type": "star"}, "star"),
            ({"type": "arrow", "from": [0, 0]}, "'to'"),
            ({"type": "rectangle", "x": 0, "y": 0, "width": 10}, "height"),
            ({"type": "text", "x": 0, "y": 0}, "'text'"),
            ({"type": "line", "from": [0, 0], "to": [5, 5], "color": "not a colour"}, "'color'"),
            ({"type": "rectangle", "x": 0, "y": 0, "width": 9, "height": 9, "fill": "x"}, "'fill'"),
            (
                {"type": "blur", "x": 0, "y": 0, "width": 9, "height": 9, "strength": 99},
                "'strength'",
            ),
        ],
    )
    def test_a_wrong_mark_is_named_by_its_place(self, tmp_path, mark, named):
        result, _image = _annotated(tmp_path, {"type": "step", "x": 1, "y": 1}, mark)

        assert result["isError"] is True
        assert words_in(result).startswith("Mark 2")
        assert named in words_in(result)
        assert not (tmp_path / "shot annotated.png").exists()

    def test_no_marks_is_refused(self, tmp_path):
        result, _image = _annotated(tmp_path)

        assert result["isError"] is True

    def test_it_can_be_written_over_a_path_of_its_own(self, tmp_path):
        source = solid_picture(tmp_path / "shot.png")
        target = tmp_path / "out.png"

        call(
            tools(), "annotate_image", path=str(source), save_path=str(target),
            marks=[{"type": "step", "x": 20, "y": 20}],
        )

        assert QImage(str(target)).width() == 200
