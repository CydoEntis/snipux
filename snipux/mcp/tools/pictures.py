"""Pictures in and out: reading one from a path, writing one where it was asked
to go, and showing one to the model."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt
from PySide6.QtGui import QImage

from snipux import config, output

from ..toolbox import ToolError
from . import arguments as read
from .recent import remember

# Wide enough to read a screen's text, narrow enough that one reply does not
# fill a model's context: the saved file is always full size.
DEFAULT_MAX_WIDTH = 1568
_WRITABLE = (".png", ".jpg", ".jpeg")

MAX_WIDTH_PROPERTY = {
    "type": "integer",
    "minimum": 64,
    "maximum": 16384,
    "default": DEFAULT_MAX_WIDTH,
    "description": (
        "Widest the picture shown in this reply may be; a wider one is scaled down "
        "for the reply only. The saved file is always full size."
    ),
}

SAVE_PATH_PROPERTY = {
    "type": "string",
    "description": (
        "Where to write the picture: a path ending in .png, .jpg or .jpeg. "
        "Its folder is made if need be."
    ),
}


def load(path: Path) -> QImage:
    image = QImage(str(path))
    if image.isNull():
        raise ToolError(f"{path} is not a picture Snipux can read.")
    # Whatever the file says about the screen it came from, its pixels are
    # the coordinates every tool here takes.
    image.setDevicePixelRatio(1.0)
    return image


def save(image: QImage, save_path: str | None, default: Callable[[], Path]) -> Path:
    """Write `image` to `save_path`, or where `default` says when none was
    given, and put it on the Recent list. `default` makes its folder, so it
    is asked only then."""
    path = _asked_for(save_path) if save_path else None
    try:
        path = path or default()
        path.parent.mkdir(parents=True, exist_ok=True)
        output.write_image(image, path)
    except OSError as exc:
        where = path or "the folder for it"
        raise ToolError(f"The picture could not be written to {where}: {exc}") from exc
    remember(path)
    return path


def _asked_for(save_path: str) -> Path:
    path = Path(save_path).expanduser().resolve()
    if path.suffix.lower() not in _WRITABLE:
        raise ToolError(f"'save_path' must end in .png, .jpg or .jpeg, not {path.name!r}.")
    return path


def capture_path() -> Path:
    """A new file where Snipux saves snips, named and typed as Settings says."""
    folder = config.load_save_folder()
    return output._unused_path(folder, None, config.load_screenshot_format())


def beside(source: Path, word: str) -> Path:
    """A new PNG next to `source`: "shot.png" and "annotated" make
    "shot annotated.png", or "shot annotated (2).png" when that is taken."""
    # The name goes through the filename pattern's date directives; a "%" in
    # it is meant literally.
    pattern = f"{source.stem} {word}".replace("%", "%%")
    return output._unused_path(source.parent, pattern, "png")


def max_width(arguments: dict) -> int:
    return read.whole_number(arguments, "max_width", DEFAULT_MAX_WIDTH, 64, 16384)


def shown(image: QImage, widest: int) -> tuple[dict, QSize]:
    """`image` as an MCP image block, no wider than `widest`, and the size it
    went at."""
    if image.width() > widest:
        image = image.scaledToWidth(widest, Qt.TransformationMode.SmoothTransformation)
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    encoded = base64.b64encode(bytes(data)).decode("ascii")
    return {"type": "image", "data": encoded, "mimeType": "image/png"}, image.size()


def size_words(size: QSize) -> str:
    return f"{size.width()}x{size.height()} pixels"


def reply_note(full: QSize, sent: QSize) -> str:
    """What the model needs to know when what it sees is not the file's size."""
    if sent == full:
        return ""
    return (
        f" The picture shown here is scaled down to {size_words(sent)}; positions in "
        f"the file (for annotate_image) are in its own {size_words(full)}."
    )
