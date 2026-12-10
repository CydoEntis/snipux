"""What an image can be written as, and where Save As suggests."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QImageWriter, QPainter

from .. import setup_desktop
from ..i18n import tr

_OPAQUE_FORMATS = ("jpg", "jpeg", "jfif", "bmp", "ppm")


def image_format(path: Path) -> str:
    """The format `path`'s name asks for."""
    return path.suffix.lstrip(".").lower()


def writable_formats() -> set[str]:
    """No list of our own to drift out of step with Qt's. GIF, SVG, SVGZ,
    PDF and TGA are ones it only reads."""
    return {bytes(name).decode() for name in QImageWriter.supportedImageFormats()}


def writable_path(path: Path) -> Path:
    """`path`, under a name that says what will be in it.

    An extension-less name typed into the dialog would be written as a PNG
    that nothing opens by double-click. And the format is the one the name
    asks for: always writing PNG put PNG bytes in a file called .jpg, which
    the next Save then rewrote as a real JPEG. A suffix Qt cannot write gets
    .png added rather than a file that lies about what it is.
    """
    if path.suffix == "":
        path = path.with_suffix(".png")
    if image_format(path) not in writable_formats():
        path = path.with_name(path.name + ".png")
    return path


def write(image: QImage, path: Path) -> bool:
    """Where there is nothing of the picture is white in a format that cannot
    leave it out: Qt's own answer is black."""
    if image.hasAlphaChannel() and image_format(path) in _OPAQUE_FORMATS:
        opaque = QImage(image.size(), QImage.Format.Format_RGB32)
        opaque.fill(Qt.GlobalColor.white)
        painter = QPainter(opaque)
        painter.drawImage(opaque.rect(), image)
        painter.end()
        image = opaque
    return image.save(str(path), image_format(path).upper())


def save_filters() -> str:
    """PNG, then whichever of JPEG and WebP this Qt build can write."""
    writable = writable_formats()
    filters = [tr("PNG image ({patterns})", patterns="*.png")]
    if "jpg" in writable:
        filters.append(tr("JPEG image ({patterns})", patterns="*.jpg *.jpeg"))
    if "webp" in writable:
        filters.append(tr("WebP image ({patterns})", patterns="*.webp"))
    return ";;".join(filters)


def suggested_path(saved: Path | None) -> Path:
    """Where Save As starts, for an image last written to `saved`."""
    # A `.png` there is always a real suggestion -- Save As writes PNG, and
    # an ordinary snip's own path already sits in the snips folder. An
    # opened image in some other format is not: its own path is where Save
    # just failed to write, in a format the dialog's "PNG image" filter
    # cannot save anyway, so the snips folder is the suggestion that is
    # actually still true.
    if saved is not None and saved.suffix.lower() == ".png":
        return saved
    return setup_desktop.load_save_folder() / "snip.png"
