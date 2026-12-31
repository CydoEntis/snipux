"""What the two processes say to each other: a line of JSON's worth, and the
bytes of a picture where there is one."""

from __future__ import annotations

import json
import struct
from typing import Iterator

from PySide6.QtGui import QImage

# How long each of the two is.
_HEAD = struct.Struct(">II")
_FORMAT = QImage.Format.Format_ARGB32_Premultiplied


def framed(message: dict, picture: bytes = b"") -> bytes:
    said = json.dumps(message, ensure_ascii=False).encode("utf-8")
    return _HEAD.pack(len(said), len(picture)) + said + picture


class Reader:
    """Whole messages out of whatever has arrived."""

    def __init__(self) -> None:
        self._waiting = bytearray()

    def feed(self, arrived: bytes) -> Iterator[tuple[dict, bytes]]:
        self._waiting += arrived
        while len(self._waiting) >= _HEAD.size:
            said, drawn = _HEAD.unpack_from(self._waiting)
            end = _HEAD.size + said + drawn
            if len(self._waiting) < end:
                return
            message = json.loads(self._waiting[_HEAD.size:_HEAD.size + said])
            picture = bytes(self._waiting[_HEAD.size + said:end])
            del self._waiting[:end]
            yield message, picture


def picture_sent(picture: QImage) -> tuple[dict, bytes]:
    drawn = picture.convertToFormat(_FORMAT)
    about = {
        "width": drawn.width(), "height": drawn.height(), "stride": drawn.bytesPerLine(),
        "ratio": drawn.devicePixelRatio(),
    }
    return about, bytes(drawn.constBits())


def picture_read(about: dict, drawn: bytes) -> QImage:
    # Copied: the image would only borrow the bytes.
    picture = QImage(
        drawn, about["width"], about["height"], about["stride"], _FORMAT
    ).copy()
    picture.setDevicePixelRatio(about["ratio"])
    return picture
