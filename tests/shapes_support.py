"""Images to draw marks on, and ways to read back what was painted. For the
test_shapes_*.py files."""

from __future__ import annotations

import itertools

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, qBlue, qGreen, qRed, qRgb

BACKGROUND = qRgb(255, 255, 255)
RED = QColor(255, 0, 0)
BLUE = QColor(0, 0, 255)
# No channel at 0 or 255, so a tint of it can only be this colour's own.
TEAL = QColor(20, 140, 160)
MAGENTA = QColor(255, 0, 255)


def make_image(size=(100, 100), fill_color=BACKGROUND) -> QImage:
    image = QImage(*size, QImage.Format.Format_RGB32)
    image.fill(fill_color)
    return image


def make_gradient_image(size=(80, 80)) -> QImage:
    # A left-to-right red ramp, not a flat fill: Blur/Pixelate over a flat
    # region would look identical (there'd be nothing to average), so
    # telling them apart needs a base image with real per-pixel variation.
    width, height = size
    image = QImage(width, height, QImage.Format.Format_RGB32)
    for x in range(width):
        red = round(255 * x / (width - 1))
        image.setPixelColor(x, 0, QColor(red, 0, 0))
        for y in range(1, height):
            image.setPixelColor(x, y, image.pixelColor(x, 0))
    return image


def ink_runs(image: QImage, y: int, x_from: int, x_to: int) -> list[tuple[bool, int]]:
    """Each unbroken run of pixels along row `y`, as (inked, length) -- for a
    dashed line, its dashes and gaps in order. Inked means the green channel
    is nearer ink's 0 than the white background's 255, which holds for RED
    and BLUE alike, so an antialiased edge pixel lands on one side or the
    other rather than being a third thing.
    """
    runs: list[list] = []
    for x in range(x_from, x_to):
        inked = image.pixelColor(x, y).green() < 128
        if runs and runs[-1][0] == inked:
            runs[-1][1] += 1
        else:
            runs.append([inked, 1])
    return [(inked, length) for inked, length in runs]


def ink_edges(image: QImage, y: int, x_from: int, x_to: int) -> list[int]:
    """The x positions along row `y` where ink starts or stops."""
    lengths = (length for _inked, length in ink_runs(image, y, x_from, x_to))
    return [x_from + edge for edge in itertools.accumulate(lengths)][:-1]


def half_max_width(image: QImage, pixels) -> int:
    """How many of `pixels` -- (x, y) pairs in `image`'s own pixels, running
    straight across a stroke on a white ground -- the ink darkens past half
    its own depth. That is the stroke's width however opaque its ink, and
    wherever its antialiased edges happen to fall.
    """
    greens = [image.pixelColor(x, y).green() for x, y in pixels]
    half = (max(greens) + min(greens)) / 2
    return sum(1 for green in greens if green < half)


def painted_extent(image: QImage) -> tuple[int, int, int]:
    """(pixels, width, height): how many pixels of a white image anything
    painted noticeably, and the size of the box they span."""
    xs, ys = [], []
    for y in range(image.height()):
        for x in range(image.width()):
            rgb = image.pixel(x, y)
            if min(qRed(rgb), qGreen(rgb), qBlue(rgb)) < 223:
                xs.append(x)
                ys.append(y)
    return len(xs), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1


def solid_image(width: int, height: int, colour: QColor = MAGENTA) -> QImage:
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(colour)
    return image


def colour_bounds(image: QImage, colour: QColor) -> QRect:
    """The smallest rect holding every pixel of `image` that is exactly
    `colour` -- a solid mark's extent, less whatever its edges blended --
    in the image's own pixels."""
    target = colour.rgb()
    xs, ys = [], []
    for y in range(image.height()):
        for x in range(image.width()):
            if image.pixel(x, y) == target:
                xs.append(x)
                ys.append(y)
    if not xs:
        return QRect()
    return QRect(min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)


def assert_edges_near(found: QRect, expected: QRect, tolerance: int = 1) -> None:
    assert abs(found.left() - expected.left()) <= tolerance, (found, expected)
    assert abs(found.top() - expected.top()) <= tolerance, (found, expected)
    assert abs(found.right() - expected.right()) <= tolerance, (found, expected)
    assert abs(found.bottom() - expected.bottom()) <= tolerance, (found, expected)
