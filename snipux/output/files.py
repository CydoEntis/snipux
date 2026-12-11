"""Writing a snip to disk, and what its file is called."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter

from .. import setup_desktop
from ..design import tokens
from ..i18n import tr

JPEG_SUFFIXES = (".jpg", ".jpeg", ".jfif")


def display_path(path: Path | None) -> str:
    r"""A path as a person should read it: `~`-relative where it sits under
    their home directory, whole where it doesn't.

    Here rather than in each window, because all three of them show a
    written-to path and had grown their own copy. The player's copy built
    `"~/" + ...`, which on Windows produced
    `~/Pictures\snipux\Screenshot from ....png` -- one path spelled two ways
    in a single string, in the label whose whole job is saying where the
    file went. `os.sep` is what `relative_to()` renders with, so it is what
    the prefix has to use.
    """
    if path is None:
        return tr("Not saved to disk")
    try:
        return f"~{os.sep}{Path(path).relative_to(Path.home())}"
    except ValueError:
        return str(path)


def save_image(
    image: QImage,
    directory: Path | str | None = None,
    *,
    pattern: str | None = None,
) -> Path:
    """Write `image` into `directory` (or `~/Pictures` by default) under the
    filename pattern from Settings, in the format chosen there, and return
    the path written.

    The directory is created if it doesn't exist — "save without naming it"
    implies this must not fail just because `~/Pictures` isn't there yet on
    a fresh machine.

    `pattern` is read from Settings when not given. It used not to be read
    at all: Settings stored it and previewed the name it would make, and
    every snip was still called "Screenshot from ...".

    Never over an existing file. The default pattern counts in seconds and
    a user's own may not count at all, so two saves could land on one name
    and the second silently replaced the first; a later one gets " (2)".
    """
    path = _unused_path(directory, pattern, setup_desktop.load_screenshot_format())
    write_image(image, path)
    return path


# Names promised to a `save_image_later` whose file is not written yet. A
# second save inside the same second would otherwise be given the same
# name -- nothing is on disk under it to say it is taken -- and replace
# the first when it landed.
_promised_paths: set[Path] = set()


def _unused_path(
    directory: Path | str | None,
    pattern: str | None,
    extension: str = "png",
    fallback: str | None = None,
) -> Path:
    """Where the next save into `directory` goes: the Settings pattern's
    name, or that name with " (2)", " (3)"... when it is taken. Makes the
    folder, and so raises `OSError` where it cannot be made.

    `fallback` is the pattern for a name strftime refuses: the snip's own
    default unless the caller's kind of capture has another."""
    if directory is None:
        directory = Path.home() / "Pictures"
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)

    if pattern is None:
        pattern = setup_desktop.load_filename_pattern()
    try:
        path = Path(
            setup_desktop.preview_filename(directory, pattern, extension=extension)
        )
    except ValueError:
        # A pattern strftime refuses is not worth losing the snip over.
        path = Path(
            setup_desktop.preview_filename(
                directory,
                fallback or tokens.FILENAME_DEFAULT,
                extension=extension,
            )
        )
    stem, number = path.stem, 2
    while path.exists() or path in _promised_paths:
        path = path.with_name(f"{stem} ({number}){path.suffix}")
        number += 1
    # A pattern may name a folder of its own ("%Y-%m/snip %H%M%S").
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def on_white(image: QImage) -> QImage:
    """`image` with white wherever there is nothing of it, for a format that
    cannot leave that out: Qt's own answer is black."""
    if not image.hasAlphaChannel():
        return image
    opaque = QImage(image.size(), QImage.Format.Format_RGB32)
    opaque.fill(Qt.GlobalColor.white)
    painter = QPainter(opaque)
    painter.drawImage(opaque.rect(), image)
    painter.end()
    return opaque


def _encode(image: QImage, target: Path, suffix: str) -> bool:
    """`image` into `target`, as a JPEG where `suffix` says so and a PNG
    otherwise."""
    if suffix.lower() in JPEG_SUFFIXES:
        return on_white(image).save(str(target), "JPEG", setup_desktop.load_jpeg_quality())
    return image.save(str(target), "PNG")


def write_image(image: QImage, path: Path) -> None:
    """Write `image` to `path` in the format its name asks for, whole or not
    at all.

    Encoded under a temporary name beside it and renamed once complete, so
    the real name never holds half a picture: quitting, a crash or a full
    disk part-way through leaves no file there, rather than one that opens
    as a broken image. Safe to call off the UI thread with an image no
    other thread is using.
    """
    part = path.with_name(f"{path.name}.part")
    try:
        # QImage.save() reports failure by returning False, not by raising,
        # and a disk that is full or a folder that has been made read-only
        # both land here. Ignoring it returned a path to a file that was
        # never written, and every caller believed it: the overlay toasted
        # "Saved to ~/Pictures", and app added the missing file to the
        # Recent list. Raising is what gives the caller something to tell
        # the user -- `review` already checks the same boolean for its
        # own writes.
        if not _encode(image, part, path.suffix):
            raise OSError(tr("could not write {path}", path=path))
        os.replace(part, path)
    except OSError:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            # The write is what failed and what the caller is told about;
            # a leftover that cannot be removed either changes nothing.
            pass
        raise
