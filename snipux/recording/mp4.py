"""Whether a recorder finished the MP4 it was writing."""

from __future__ import annotations

import os


def _mp4_is_finalised(path: str) -> bool:
    """Whether the MP4 at `path` has its moov atom, complete.

    The recorder writes the video data first and the moov atom -- the
    index no player can do without -- last, so a file that has one is a
    file the recorder finished. Only the box headers are read, eight or
    sixteen bytes each, so this costs the same for an hour as for a
    second. An unreadable or missing file is not finalised.
    """
    try:
        with open(path, "rb") as file:
            size_on_disk = os.fstat(file.fileno()).st_size
            offset = 0
            while offset + 8 <= size_on_disk:
                file.seek(offset)
                header = file.read(16)
                box_size = int.from_bytes(header[:4], "big")
                if box_size == 1:
                    # A box over 4GB keeps its real size after its type.
                    box_size = int.from_bytes(header[8:16], "big")
                elif box_size == 0:
                    box_size = size_on_disk - offset  # "to the end of the file"
                if box_size < 8:
                    return False
                if header[4:8] == b"moov":
                    return offset + box_size <= size_on_disk
                offset += box_size
    except OSError:
        return False
    return False
