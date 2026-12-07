"""The GIF encoder, read back by Qt's own GIF reader."""

from __future__ import annotations

import io
import random

import pytest
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRect
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter

from snipux.player.export.gif.rows import changed_rect
from snipux.player.export.gif.writer import GifWriter

RGB = QImage.Format.Format_RGB32


def written(*frames, end):
    """`frames` -- (picture, when) -- as the bytes of a GIF."""
    out = io.BytesIO()
    writer = GifWriter(out, frames[0][0].width(), frames[0][0].height())
    for image, at in frames:
        writer.add(image, at)
    writer.finish(end)
    return out.getvalue()


def read(data):
    """Every (picture, delay in ms) of a GIF."""
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer, b"gif")
    frames = []
    while True:
        image = reader.read()
        if image.isNull():
            return frames
        frames.append((image.convertToFormat(RGB), reader.nextImageDelay()))


def filled(colour, width=20, height=12):
    image = QImage(width, height, RGB)
    image.fill(QColor(colour))
    return image


def noise(width, height, colours, seed=0):
    """Nothing in it repeats for long, which is what makes LZW's code size
    grow and its table fill."""
    chance = random.Random(seed)
    table = [0xFF000000 | chance.randrange(1 << 24) for _ in range(colours)]
    image = QImage(width, height, QImage.Format.Format_Indexed8)
    image.setColorTable(table)
    for y in range(height):
        row = image.scanLine(y)
        row = row[:width]
        row[0:width] = bytes(chance.randrange(colours) for _ in range(width))
    return image.convertToFormat(RGB)


@pytest.mark.parametrize("colours", [2, 200, 256])
def test_up_to_256_colours_come_back_exactly(colours):
    for seed, width in enumerate((1, 2, 3, 7, 255, 256, 257, 511, 1000, 2500)):
        image = noise(width, 1, colours, seed)
        ((shown, _delay),) = read(written((image, 0.0), end=1.0))
        assert shown == image, width


def test_a_picture_that_fills_the_code_table_comes_back_exactly():
    image = noise(120, 120, 256)

    ((shown, _delay),) = read(written((image, 0.0), end=1.0))

    assert shown == image


def test_more_colours_than_fit_come_back_close():
    image = QImage(64, 64, RGB)
    for x in range(64):
        for y in range(64):
            image.setPixelColor(x, y, QColor(x * 4, y * 4, (x + y) * 2))

    ((shown, _delay),) = read(written((image, 0.0), end=1.0))

    worst = max(
        abs(a - b)
        for x in range(0, 64, 3) for y in range(0, 64, 3)
        for a, b in zip(
            image.pixelColor(x, y).getRgb()[:3], shown.pixelColor(x, y).getRgb()[:3]
        )
    )
    assert worst <= 24


def test_each_frame_is_shown_until_the_next():
    frames = read(written(
        (filled("red"), 0.0), (filled("lime"), 0.5), (filled("blue"), 0.75), end=2.0
    ))

    assert [image.pixelColor(0, 0).name() for image, _ in frames] == [
        "#ff0000", "#00ff00", "#0000ff"
    ]


def test_the_delays_add_up_however_each_one_rounds():
    # A fifteenth of a second is no whole number of hundredths.
    data = written(
        *[(filled(QColor(n * 8, 0, 0)), n / 15) for n in range(30)], end=2.0
    )

    delays = []
    at = data.find(b"\x21\xf9\x04")
    while at >= 0:
        delays.append(int.from_bytes(data[at + 4:at + 6], "little"))
        at = data.find(b"\x21\xf9\x04", at + 1)
    assert len(delays) == 30 and sum(delays) == 200


def test_only_what_changed_is_written_and_the_rest_stays():
    first = filled("white", 200, 100)
    second = first.copy()
    painter = QPainter(second)
    painter.fillRect(QRect(150, 60, 10, 5), QColor("black"))
    painter.end()

    data = written((first, 0.0), (second, 0.5), end=1.0)

    assert [image for image, _ in read(data)] == [first, second]
    header = data.index(b"\x2c", data.index(b"\x2c") + 1)
    left, top = (int.from_bytes(data[header + i:header + i + 2], "little") for i in (1, 3))
    assert (left, top) == (150, 60)


def test_a_frame_like_the_last_is_not_written_again():
    frames = read(written((filled("red"), 0.0), (filled("red"), 0.5), end=1.0))

    assert len(frames) == 1


class TestChangedRect:
    def _rows(self, *lines):
        return [line.encode() for line in lines]

    def test_nothing(self):
        same = self._rows("aabb", "ccdd")
        assert changed_rect(same, list(same), 2).isEmpty()

    @pytest.mark.parametrize("x, y", [(0, 0), (4, 0), (2, 1), (0, 2), (4, 2)])
    def test_one_pixel(self, x, y):
        before = self._rows("a" * 10, "a" * 10, "a" * 10)
        after = list(before)
        after[y] = before[y][: x * 2] + b"zz" + before[y][x * 2 + 2:]
        assert changed_rect(before, after, 2) == QRect(x, y, 1, 1)

    def test_two_apart(self):
        before = self._rows("a" * 10, "a" * 10, "a" * 10)
        after = self._rows("a" * 8 + "zz", "a" * 10, "aa" + "zz" + "a" * 6)
        assert changed_rect(before, after, 2) == QRect(1, 0, 4, 3)
