"""A file to drag out that is never on disk: Windows calls it a virtual file,
which is a description of it and its bytes, both on the clipboard formats a
drag carries.
"""

from __future__ import annotations

import struct

from PySide6.QtCore import QMimeData

# Qt registers the Windows format named in one of these as it is.
_FORMAT = 'application/x-qt-windows-mime;value="{}"'
DESCRIPTOR = _FORMAT.format("FileGroupDescriptorW")
CONTENTS = _FORMAT.format("FileContents")

# shlobj_core.h.
_FD_FILESIZE = 0x40
_FD_UNICODE = 0x80000000
_MAX_PATH = 260


def offer(mime: QMimeData, name: str, content: bytes) -> None:
    mime.setData(DESCRIPTOR, describe(name, len(content)))
    mime.setData(CONTENTS, content)


def describe(name: str, size: int) -> bytes:
    """A FILEGROUPDESCRIPTORW of one FILEDESCRIPTORW."""
    encoded = name[: _MAX_PATH - 1].encode("utf-16-le")
    return struct.pack(
        "<I I 16s 8s 8s I 8s 8s 8s I I 520s",
        1,
        _FD_FILESIZE | _FD_UNICODE,
        b"", b"", b"",      # clsid, sizel, pointl
        0,                  # dwFileAttributes
        b"", b"", b"",      # the three times
        size >> 32, size & 0xFFFFFFFF,
        encoded,
    )
