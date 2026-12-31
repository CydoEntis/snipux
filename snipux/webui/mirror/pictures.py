"""Pictures on their way to the page: each sent once, named ever after."""

from __future__ import annotations

import base64
import hashlib
from typing import Callable

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage, QPixmap


class Pictures:
    def __init__(self) -> None:
        self._sent: set[str] = set()
        self._fresh: dict[str, str] = {}
        # The names of those that are read anew, by what they are of.
        self._names: dict[str, str] = {}

    def add(self, picture: QPixmap | QImage) -> str | None:
        """The name `picture` goes by on the page."""
        if picture.isNull():
            return None
        name = format(picture.cacheKey(), "x")
        if name not in self._sent:
            self._sent.add(name)
            self._fresh[name] = _as_url(picture)
        return name

    def add_drawn(self, picture: QPixmap) -> str | None:
        """The same for one drawn anew each time, which only its own pixels
        can say was sent before."""
        if picture.isNull():
            return None
        url = _as_url(picture)
        name = hashlib.sha1(url.encode("ascii")).hexdigest()[:16]
        if name not in self._sent:
            self._sent.add(name)
            self._fresh[name] = url
        return name

    def add_for(self, key: str, read: Callable[[], QPixmap | QImage | None]) -> str | None:
        """The same for one its owner may forget and read again: `read` is
        asked only until there has been one for `key`."""
        if key not in self._names:
            picture = read()
            name = None if picture is None else self.add(picture)
            if name is None:
                return None
            self._names[key] = name
        return self._names[key]

    def sent(self, key: str) -> str | None:
        return self._names.get(key)

    def take_fresh(self) -> dict[str, str]:
        fresh, self._fresh = self._fresh, {}
        return fresh

    def forget(self) -> None:
        """The page starts over and has none of them."""
        self._sent.clear()
        self._fresh.clear()
        self._names.clear()


def _as_url(picture: QPixmap | QImage) -> str:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    see_through = picture.hasAlphaChannel()
    picture.save(buffer, "PNG" if see_through else "JPG", -1 if see_through else 90)
    data = base64.b64encode(buffer.data().data()).decode("ascii")
    return f"data:image/{'png' if see_through else 'jpeg'};base64,{data}"
