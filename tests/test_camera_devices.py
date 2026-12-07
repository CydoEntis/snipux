from types import SimpleNamespace

from PySide6.QtCore import QSize

from camera_fakes import FRONT, USB
from snipux.camera.devices import modest_format, pick


def _format(width, height):
    return SimpleNamespace(resolution=lambda: QSize(width, height))


class TestPick:
    def test_the_chosen_camera(self):
        assert pick([FRONT, USB], USB.id) == USB

    def test_the_first_there_is_when_the_chosen_one_has_gone(self):
        assert pick([FRONT, USB], "unplugged") == FRONT

    def test_none_when_there_is_no_camera(self):
        assert pick([], FRONT.id) is None


class TestModestFormat:
    def test_the_smallest_that_is_tall_enough(self):
        formats = [_format(3840, 2160), _format(640, 480), _format(1280, 720), _format(320, 240)]

        assert modest_format(formats).resolution() == QSize(640, 480)

    def test_the_largest_when_none_is_tall_enough(self):
        formats = [_format(160, 120), _format(320, 240)]

        assert modest_format(formats).resolution() == QSize(320, 240)

    def test_none_for_a_camera_listing_none(self):
        assert modest_format([]) is None
