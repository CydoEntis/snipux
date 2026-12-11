"""Draws QR codes for the tests to read."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter

from snipux.qr import codewords, reedsolomon
from snipux.qr.blocks import blocks
from snipux.qr.layout import _alignment, data_places

_LEVELS = {level: bits for bits, level in codewords._LEVELS.items()}


def encoded(text: str, version: int, level: str = "M", mask: int = 2) -> list[list[bool]]:
    size = 17 + 4 * version
    modules = [[False] * size for _row in range(size)]
    _draw_squares(modules)
    _draw_lines_and_small_squares(modules, version)
    _draw_format(modules, level, mask)
    sent = _interleaved(_data(text, version, level), blocks(version, level))
    bits = [byte >> bit & 1 for byte in sent for bit in range(7, -1, -1)]
    for place, (row, column) in enumerate(data_places(size, version)):
        bit = bits[place] if place < len(bits) else 0
        modules[row][column] = bool(bit) != (codewords._MASKS[mask](row, column) == 0)
    return modules


def drawn(
    modules, scale: float, *, turned: float = 0, dark="#123456", light="#ffffff", logo=0
) -> QImage:
    """Centred in a picture with room around it."""
    across = len(modules) * scale
    side = int(across * 1.6)
    image = QImage(side, side, QImage.Format.Format_RGB32)
    image.fill(QColor(light))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, bool(turned))
    painter.translate(side / 2, side / 2)
    painter.rotate(turned)
    painter.setPen(Qt.PenStyle.NoPen)
    for row, line in enumerate(modules):
        for column, on in enumerate(line):
            if on:
                painter.fillRect(
                    QRectF(column * scale - across / 2, row * scale - across / 2, scale, scale),
                    QColor(dark),
                )
    painter.fillRect(QRectF(-logo / 2, -logo / 2, logo, logo), QColor("#ff5050"))
    painter.end()
    return image


def _data(text: str, version: int, level: str) -> bytes:
    written = text.encode()
    bits = f"0100{len(written):0{8 if version <= 9 else 16}b}"
    bits += "".join(f"{byte:08b}" for byte in written)
    room = sum(data for data, _check in blocks(version, level))
    bits += "0" * min(4, room * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = bytes(int(bits[at : at + 8], 2) for at in range(0, len(bits), 8))
    assert len(data) <= room, "too much to say in this version"
    return data + bytes([0xEC, 0x11] * room)[: room - len(data)]


def check_bytes(data: bytes, count: int) -> bytes:
    generator = [1]
    for each in range(count):
        root = reedsolomon._power(each)
        generator = [
            a ^ reedsolomon._times(b, root)
            for a, b in zip([*generator, 0], [0, *generator])
        ]
    rest = [*data, *[0] * count]
    for place in range(len(data)):
        lead = rest[place]
        for at, coefficient in enumerate(generator):
            rest[place + at] ^= reedsolomon._times(coefficient, lead)
    return bytes(rest[-count:])


def _interleaved(data: bytes, shapes) -> bytes:
    pieces, at = [], 0
    for length, check in shapes:
        piece = data[at : at + length]
        pieces.append((piece, check_bytes(piece, check)))
        at += length
    sent = bytearray()
    for part in (0, 1):
        for place in range(max(len(piece[part]) for piece in pieces)):
            sent += bytes(piece[part][place] for piece in pieces if place < len(piece[part]))
    return bytes(sent)


def _draw_squares(modules) -> None:
    size = len(modules)
    for top, left in ((0, 0), (0, size - 7), (size - 7, 0)):
        for row in range(7):
            for column in range(7):
                ring = max(abs(row - 3), abs(column - 3))
                modules[top + row][left + column] = ring != 2


def _draw_lines_and_small_squares(modules, version: int) -> None:
    size = len(modules)
    for place in range(8, size - 8):
        modules[6][place] = modules[place][6] = place % 2 == 0
    for top, left in _alignment(size, version):
        for row in range(-2, 3):
            for column in range(-2, 3):
                modules[top + row][left + column] = max(abs(row), abs(column)) != 1


def _draw_format(modules, level: str, mask: int) -> None:
    last = len(modules) - 1
    value = codewords._encoded(_LEVELS[level] << 3 | mask)
    beside = [(8, c) for c in (0, 1, 2, 3, 4, 5, 7, 8)] + [(7, 8)]
    beside += [(r, 8) for r in (5, 4, 3, 2, 1, 0)]
    apart = [(last - r, 8) for r in range(7)] + [(8, last - 7 + c) for c in range(8)]
    for places in (beside, apart):
        for at, (row, column) in enumerate(places):
            modules[row][column] = bool(value >> (14 - at) & 1)
    modules[last - 7][8] = True
