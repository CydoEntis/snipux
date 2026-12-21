"""Putting something on the clipboard."""

from __future__ import annotations

from functools import partial
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QMimeData, QUrl
from PySide6.QtGui import QGuiApplication, QImage

from .history import CopiedItem, keep_as_newest, remember, told_once
from .wlcopy import keep_after_quit


def _settle_clipboard() -> None:
    """Make sure the compositor has taken what was just put on the clipboard
    before anything else happens -- one round trip, `QGuiApplication.sync()`.

    On Wayland a selection is only accepted from the client with keyboard
    focus, and Qt hands it over asynchronously. Every copy here is followed
    at once by the overlay closing, so without the round trip the window
    could be gone -- and its focus with it -- before the compositor saw the
    request. Measured on GNOME 46: Enter copied and toasted "Copied to
    clipboard" while the clipboard kept whatever it held before; a button
    click happened to win the race. On X11 this is an XSync, and costs
    nothing.
    """
    QGuiApplication.sync()


def _png_bytes(image: QImage) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return buffer.data().data()


def copy_image_to_clipboard(
    image: QImage, *, saved_as: Path | None = None, pin_id: str = ""
) -> None:
    """Place `image` on the clipboard: the in-process Qt clipboard always,
    and (best-effort) `wl-copy` as well when it's on PATH.

    Wayland's Qt clipboard is owned by the process that set it and dies the
    instant it exits, per CLAUDE.md — piping the same image to `wl-copy`
    (which persists independently) is what lets a copied snip survive the
    app closing. `shutil.which` is checked first so a missing binary is a
    silent skip rather than a raised `FileNotFoundError`, mirroring
    `_x11_shell_backend_available`'s check-first pattern in capture; the
    subprocess call itself is also guarded in case the binary vanishes
    between the check and the call, or runs but exits non-zero — either way
    this must not raise. Encoding and `wl-copy` run after this has returned;
    see `keep_after_quit`.

    `saved_as` is the file the same picture is going to, so that Recents can
    list the two as one; `pin_id` the pinned capture it is, likewise.
    """
    QGuiApplication.clipboard().setImage(image)
    _settle_clipboard()
    # A deep copy: callers hand over images backed by buffers they own and
    # are about to free (the overlay's `rendered_image()`, for one). Nothing
    # writes to this one, so the worker may read it too.
    kept = image.copy()
    remember("image", kept, saved_as, pin_id)
    keep_after_quit("image/png", partial(_png_bytes, kept))


def copy_text_to_clipboard(text: str, *, pin_id: str = "") -> None:
    """Place `text` on the clipboard: the in-process Qt clipboard always,
    and (best-effort) `wl-copy` as well when it's on PATH -- the same
    Wayland persistence `copy_image_to_clipboard` exists for, and the same
    reasoning applies here unchanged.
    """
    QGuiApplication.clipboard().setText(text)
    _settle_clipboard()
    remember("text", text, pin_id=pin_id)
    keep_after_quit("text/plain", partial(text.encode, "utf-8"))


def copy_file_to_clipboard(path: Path, *, pin_id: str = "") -> None:
    """Place a *reference* to the file at `path` on the clipboard -- the way
    Windows Snipping Tool does it, and the only way a recording can be
    copied since there is no bitmap to put there instead.

    A sibling to `copy_image_to_clipboard`, not a branch inside it: the
    `QMimeData` shape is different (a URL list, not image bytes) and so are
    the flavours involved. `QMimeData.setUrls` with a `QUrl.fromLocalFile`
    is the whole of what makes Qt's clipboard backend map this to `CF_HDROP`
    on Windows and `text/uri-list` on Linux -- there is nothing to branch on
    `sys.platform` for here.

    This function does not touch the filesystem beyond reading `path` to
    build the URL -- it does not create, move, or check that the file
    exists. Copy is save-then-copy: it's the caller's job to have written a
    real file first.
    """
    url = QUrl.fromLocalFile(str(path))

    mime = QMimeData()
    mime.setUrls([url])
    # Nautilus (and other GNOME file managers) ignore text/uri-list for
    # paste and want this flavour instead: an operation word ("copy") then
    # one URI per line, on the *same* QMimeData.
    #
    # `toEncoded()`, not `toString()`. `toString()` returns QUrl's *pretty*
    # form, which leaves spaces and non-ASCII characters exactly as they
    # are -- so this flavour used to carry `file:///.../Screen recording
    # .webm`, which is not a URI, while `setUrls` above put the properly
    # escaped one in text/uri-list. Two flavours on one QMimeData naming
    # the same file two different ways, and this is not a corner case: the
    # default filename pattern ("Screenshot from %Y-%m-%d %H-%M-%S")
    # always contains spaces, so every recording copied hit it.
    mime.setData("x-special/gnome-copied-files", b"copy\n" + bytes(url.toEncoded()))
    QGuiApplication.clipboard().setMimeData(mime)
    _settle_clipboard()
    remember("file", path, pin_id=pin_id)
    # Percent-encoded, for the same reason the GNOME flavour above is:
    # text/uri-list carries URIs, and a raw space is not one.
    uris = bytes(url.toEncoded()) + b"\n"
    keep_after_quit("text/uri-list", lambda: uris)


def recopy(item: CopiedItem) -> None:
    """Put a history entry back on the clipboard, which also moves it to
    the top of the history -- it is now the newest thing copied. It keeps the
    time it was first taken at."""
    with told_once():
        if item.kind == "image":
            copy_image_to_clipboard(item.value, saved_as=item.saved_as, pin_id=item.pin_id)
        elif item.kind == "text":
            copy_text_to_clipboard(item.value, pin_id=item.pin_id)
        else:
            copy_file_to_clipboard(item.value, pin_id=item.pin_id)
        # A pinned one is on the list of pins already, not on this one.
        if not item.pin_id:
            keep_as_newest(item)
