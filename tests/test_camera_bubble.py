import pytest
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent
from PySide6.QtWidgets import QApplication

from app_support import qapp  # noqa: F401
from camera_fakes import solid
from snipux.camera import CameraBubble, bubble_top_left, diameter_of
from snipux.camera.placement import MARGIN
from snipux.design import tokens


def _halves(left, right, width=80, height=60):
    """A picture whose left half is `left` and right half `right`."""
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(QColor(right))
    for x in range(width // 2):
        for y in range(height):
            image.setPixelColor(x, y, QColor(left))
    return image


def _painted(bubble):
    """The bubble as painted, at its own logical size whatever the scale."""
    pixmap = bubble.grab()
    return pixmap.toImage().scaled(bubble.width(), bubble.height())


def _close(colour, expected, slack=40):
    return all(
        abs(a - b) <= slack
        for a, b in zip(
            (colour.red(), colour.green(), colour.blue()),
            (expected.red(), expected.green(), expected.blue()),
        )
    )


class TestPainting:
    def test_the_picture_fills_a_circle_and_nothing_outside_it(self, qapp):
        bubble = CameraBubble("medium", mirrored=False)
        bubble.set_frame(solid("#ff0000"))

        image = _painted(bubble)
        middle = image.pixelColor(image.width() // 2, image.height() // 2)
        corner = image.pixelColor(2, 2)

        assert _close(middle, QColor("#ff0000"))
        assert corner.alpha() == 0

    def test_a_ring_goes_round_it(self, qapp):
        bubble = CameraBubble("medium", mirrored=False)
        bubble.set_frame(solid("#000000"))

        image = _painted(bubble)
        # Just inside the left edge, on the horizontal middle: the ring.
        ring = image.pixelColor(3, image.height() // 2)

        assert ring.alpha() > 0 and ring.lightness() > 150

    def test_mirrored_puts_the_left_of_the_picture_on_the_right(self, qapp):
        bubble = CameraBubble("medium", mirrored=True)
        bubble.set_frame(_halves("#ff0000", "#0000ff"))

        image = _painted(bubble)
        y = image.height() // 2
        left = image.pixelColor(image.width() // 4, y)
        right = image.pixelColor(image.width() * 3 // 4, y)

        assert _close(left, QColor("#0000ff"))
        assert _close(right, QColor("#ff0000"))

    def test_not_mirrored_keeps_it_as_the_camera_sees_it(self, qapp):
        bubble = CameraBubble("medium", mirrored=False)
        bubble.set_frame(_halves("#ff0000", "#0000ff"))

        image = _painted(bubble)
        left = image.pixelColor(image.width() // 4, image.height() // 2)

        assert _close(left, QColor("#ff0000"))

    def test_before_the_first_picture_it_is_a_dark_circle_not_a_hole(self, qapp):
        bubble = CameraBubble("small", mirrored=True)

        image = _painted(bubble)
        middle = image.pixelColor(image.width() // 2, image.height() // 4)

        assert middle.alpha() == 255 and middle.lightness() < 80


class TestSize:
    def test_each_size_is_its_own_diameter(self, qapp):
        for identifier, _label, diameter in tokens.CAMERA_BUBBLE_SIZES:
            bubble = CameraBubble(identifier, mirrored=True)
            assert (bubble.width(), bubble.height()) == (diameter, diameter)

    def test_an_unknown_size_is_auto(self):
        assert diameter_of("huge", 400) == diameter_of("auto", 400)

    @pytest.mark.parametrize("short_side, diameter", [(100, 72), (400, 96), (2000, 140)])
    def test_auto_is_a_share_of_the_short_side_within_limits(self, short_side, diameter):
        assert diameter_of("auto", short_side) == diameter

    def test_auto_follows_what_is_recorded_and_a_chosen_size_does_not(self, qapp):
        auto, small = CameraBubble("auto", mirrored=True), CameraBubble("small", mirrored=True)
        chosen = small.width()

        auto.fit_to(QRectF(0, 0, 900, 500))
        small.fit_to(QRectF(0, 0, 900, 500))

        assert auto.width() == 120
        assert small.width() == chosen

    def test_resizing_keeps_its_centre(self, qapp):
        bubble = CameraBubble("small", mirrored=True)
        bubble.move(300, 200)
        centre = QRectF(bubble.geometry()).center()

        bubble.set_size("large")

        assert bubble.width() == diameter_of("large")
        assert (QRectF(bubble.geometry()).center() - centre).manhattanLength() <= 1


class TestMenu:
    def _action(self, bubble, text):
        return next(a for a in bubble.build_menu().actions() if a.text() == text)

    def test_offers_every_size_with_the_current_one_ticked(self, qapp):
        bubble = CameraBubble("large", mirrored=True)

        ticked = [a.text() for a in bubble.build_menu().actions() if a.isChecked()]

        assert ticked == ["Large", "Round", "Mirror"]

    def test_choosing_a_shape_says_which(self, qapp):
        bubble = CameraBubble("medium", mirrored=True, shape="circle")
        chosen = []
        bubble.shape_chosen.connect(chosen.append)

        self._action(bubble, "Square").trigger()

        assert chosen == ["square"]

    def test_choosing_a_size_says_which(self, qapp):
        bubble = CameraBubble("medium", mirrored=True)
        chosen = []
        bubble.size_chosen.connect(chosen.append)

        self._action(bubble, "Small").trigger()

        assert chosen == ["small"]

    def test_mirror_and_turn_off_are_reported(self, qapp):
        bubble = CameraBubble("medium", mirrored=True)
        mirrored, off = [], []
        bubble.mirror_toggled.connect(mirrored.append)
        bubble.turned_off.connect(lambda: off.append(True))

        self._action(bubble, "Mirror").trigger()
        self._action(bubble, "Turn off camera").trigger()

        assert mirrored == [False]
        assert off == [True]


class TestWindow:
    def test_is_a_frameless_window_kept_on_top_that_never_takes_the_keyboard(self, qapp):
        flags = CameraBubble("medium", mirrored=True).windowFlags()

        for flag in (
            Qt.WindowType.FramelessWindowHint,
            Qt.WindowType.WindowStaysOnTopHint,
            Qt.WindowType.WindowDoesNotAcceptFocus,
        ):
            assert flags & flag

    def test_dragging_moves_it(self, qapp):
        bubble = CameraBubble("medium", mirrored=True)
        bubble.move(100, 100)
        start = QPointF(110, 110)

        for kind, at, buttons in (
            (QMouseEvent.Type.MouseButtonPress, start, Qt.MouseButton.LeftButton),
            (QMouseEvent.Type.MouseMove, QPointF(160, 140), Qt.MouseButton.LeftButton),
            (QMouseEvent.Type.MouseButtonRelease, QPointF(160, 140), Qt.MouseButton.NoButton),
        ):
            event = QMouseEvent(
                kind, QPointF(10, 10), at, Qt.MouseButton.LeftButton, buttons,
                Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(bubble, event)

        assert bubble.pos() == QPoint(150, 130)


class TestPlacement:
    def test_sits_in_the_bottom_left_of_the_recorded_area(self):
        top_left = bubble_top_left(QRectF(100, 50, 800, 600), 180)

        assert top_left == QPoint(100 + MARGIN, 50 + 600 - MARGIN - 180)

    def test_a_small_region_gets_it_against_its_own_corner(self):
        top_left = bubble_top_left(QRectF(100, 50, 150, 120), 180)

        assert top_left == QPoint(100, 50)


class TestShapes:
    """The corner of the bubble's box is inside a square and outside a
    circle: the shape is what the picture is clipped to."""

    def _corner_is_filled(self, shape: str) -> bool:
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QImage, QPainter

        from snipux.camera.painting import paint_bubble

        image = QImage(60, 60, QImage.Format.Format_ARGB32)
        image.fill(QColor(0, 0, 0, 0))
        painter = QPainter(image)
        paint_bubble(painter, QRectF(0, 0, 60, 60), None, mirrored=False, shape=shape)
        painter.end()
        return image.pixelColor(3, 3).alpha() > 0

    def test_a_square_fills_its_corner(self, qapp):
        assert self._corner_is_filled("square")

    def test_a_circle_leaves_its_corner_empty(self, qapp):
        assert not self._corner_is_filled("circle")


class TestOvalFrame:
    def test_an_oval_is_wider_than_it_is_high(self, qapp):
        from snipux.camera.bubble import frame_of

        frame = frame_of("medium", "oval")

        assert frame.width() > frame.height()

    def test_a_round_bubble_stays_square(self, qapp):
        from snipux.camera.bubble import frame_of

        frame = frame_of("medium", "circle")

        assert frame.width() == frame.height()
