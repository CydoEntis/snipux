"""What a picture says."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from snipux import qr

# Text recognition misses letters a few pixels tall; a small cut is enlarged.
_SMALL = 400
_ENLARGED = 2


def read(image: QImage, recognize: Callable[[QImage], list] | None) -> str:
    """The words in `image`, in the lines they are in, or what its QR code
    holds. "" when it says nothing. `recognize` is the platform's, where it has
    one, and raises what that does."""
    codes = qr.read_all(image)
    if codes:
        return "\n".join(codes)
    if recognize is None:
        return ""
    lines = recognize(_large_enough(image))
    return "\n".join(
        text for line in lines if (text := " ".join(word.text for word in line).strip())
    )


def _large_enough(image: QImage) -> QImage:
    if image.height() >= _SMALL:
        return image
    return image.scaled(
        image.size() * _ENLARGED,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
