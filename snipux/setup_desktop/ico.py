"""The app icon, as one Windows `.ico`."""

from __future__ import annotations

import struct

from .icons import vendored_icons

# What an ICONDIRENTRY can say, in pixels, and how many bytes one takes.
_MAX_EDGE = 256
_ENTRY_BYTES = 16


def render_ico() -> bytes | None:
    """Pack the vendored `design/logo/snipux-<size>.png` files into a
    single multi-resolution Windows `.ico` -- what `platform/windows.py`
    writes out for its Start Menu and Startup shortcuts to point their icon
    at (SNX-92), the Windows analogue of `install_icons()` copying the same
    PNGs into the hicolor theme on Linux.

    Wraps each PNG's own bytes into an ICO container rather than decoding
    and re-encoding them: Windows' `.ico` format has accepted PNG-compressed
    entries (instead of raw BMP ones) since Vista, so this is just building
    an `ICONDIR`/`ICONDIRENTRY` table (the stdlib `struct` module, same as
    `capture.py`'s hand-rolled `_BitmapInfoHeader`/`_RECT`) around bytes
    already on disk -- no pixel decoding, and so no reason to add an
    imaging dependency (Pillow, numpy) CLAUDE.md already rules out for a
    screenshot tool just to concatenate bytes.

    Capped at 256px: `ICONDIRENTRY`'s width/height fields are one byte each
    (0 meaning 256), so the vendored 512px master cannot be represented
    there and is left out -- every other vendored size fits.

    Returns None if no vendored PNG is usable at all, the same "nothing to
    install" shape `install_icons()` reports for the same directory, so a
    caller can tell "built a real icon" from "built nothing" without
    inspecting the bytes.
    """
    sized = []
    for size, path in vendored_icons():
        if size > _MAX_EDGE:
            continue
        try:
            sized.append((size, path.read_bytes()))
        except OSError:
            continue
    return _pack(sorted(sized)) if sized else None


def _pack(sized: list[tuple[int, bytes]]) -> bytes:
    """An ICO container around these PNGs."""
    header = struct.pack("<HHH", 0, 1, len(sized))
    directory = b""
    image_data = b""
    offset = len(header) + _ENTRY_BYTES * len(sized)
    for size, data in sized:
        edge = size if size < _MAX_EDGE else 0  # 0 means 256, per the format
        # BBBB: width, height, palette colours (0 = >=8bpp), reserved.
        # HH: colour planes (1), bits per pixel (32, RGBA).
        # II: byte count, offset from the start of the file.
        directory += struct.pack("<BBBBHHII", edge, edge, 0, 0, 1, 32, len(data), offset)
        image_data += data
        offset += len(data)
    return header + directory + image_data
