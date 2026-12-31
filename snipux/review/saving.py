"""What an image can be written as, and where Save As suggests."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QImage, QImageWriter

from .. import output, setup_desktop
from ..annotate import FooterStatus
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

    An extension-less name typed into the dialog would be written as a file
    that nothing opens by double-click. And the format is the one the name
    asks for: always writing PNG put PNG bytes in a file called .jpg, which
    the next Save then rewrote as a real JPEG. A suffix Qt cannot write gets
    the screenshot format's added rather than a file that lies about what it
    is.
    """
    extension = "." + setup_desktop.load_screenshot_format()
    if path.suffix == "":
        path = path.with_suffix(extension)
    if image_format(path) not in writable_formats():
        path = path.with_name(path.name + extension)
    return path


def write(image: QImage, path: Path) -> bool:
    """Where there is nothing of the picture is white in a format that cannot
    leave it out. A JPEG is compressed as much as Settings says."""
    if image_format(path) in _OPAQUE_FORMATS:
        image = output.on_white(image)
    is_jpeg = path.suffix.lower() in output.JPEG_SUFFIXES
    quality = setup_desktop.load_jpeg_quality() if is_jpeg else -1
    return image.save(str(path), image_format(path).upper(), quality)


def save_filters() -> str:
    """PNG and whichever of JPEG and WebP this Qt build can write, the
    screenshot format first: it is the one the dialog opens on."""
    writable = writable_formats()
    filters = [tr("PNG image ({patterns})", patterns="*.png")]
    if "jpg" in writable:
        jpeg = tr("JPEG image ({patterns})", patterns="*.jpg *.jpeg")
        filters.insert(0 if setup_desktop.load_screenshot_format() == "jpg" else 1, jpeg)
    if "webp" in writable:
        filters.append(tr("WebP image ({patterns})", patterns="*.webp"))
    return ";;".join(filters)


def suggested_path(saved: Path | None) -> Path:
    """Where Save As starts, for an image last written to `saved`."""
    # A PNG's or a JPEG's own path is always a real suggestion: an ordinary
    # snip already sits in the snips folder as one of them. An opened image
    # in some other format is not -- its own path may be where Save just
    # failed to write -- so the snips folder is the suggestion that is
    # actually still true.
    if saved is not None and saved.suffix.lower() in (".png", *output.JPEG_SUFFIXES):
        return saved
    return setup_desktop.load_save_folder() / f"snip.{setup_desktop.load_screenshot_format()}"


def say_where(
    status: FooterStatus, path: Path | None, changed: str, *, is_written: bool
) -> None:
    """`is_written` says that this window wrote the file at `path`, which is
    more than there being one."""
    word = tr("Saved in") if is_written else tr("Opened from")
    status.stands(
        path or suggested_path(None), word=tr("Saves to") if changed else word,
        written=is_written and not changed, changed=changed, move=tr("Save As…"),
    )
