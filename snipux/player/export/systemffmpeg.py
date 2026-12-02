"""The system ffmpeg, if there is one that can encode what the menu offers.

snipux does not depend on ffmpeg and never requires it. It *uses* one if the
system already has it, because the difference is large and visible: with it,
"Export MP4" is real H.264 that plays in a browser, and GIF and trimmed WebM
become possible at all. Without it everything still works, one codec down.
Detected at runtime, verified by asking the binary what it can encode, and
cached -- never assumed from its presence on PATH, since a minimal build may
carry none of the encoders that matter.
"""

from __future__ import annotations

import functools
import re
import shutil
import subprocess

_FFMPEG_NEEDS = ("libx264", "libvpx-vp9", "gif")


@functools.lru_cache(maxsize=None)
def system_ffmpeg() -> str | None:
    """Path to a system ffmpeg that can encode what the menu offers, or None.

    Probed once per process. `-encoders` is a ~100ms subprocess and the
    answer cannot change while snipux runs, so paying for it lazily on the
    first export or menu open costs nothing at startup.
    """
    binary = shutil.which("ffmpeg")
    if binary is None:
        return None
    # A binary that will not answer is a binary we will not rely on.
    listing = _asked(binary, "-encoders")
    return binary if all(f" {name} " in listing for name in _FFMPEG_NEEDS) else None


def _asked(binary: str, question: str) -> str:
    try:
        return subprocess.run(
            [binary, "-hide_banner", question], capture_output=True, text=True, timeout=10
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def ffmpeg_says_it_is(binary: str) -> str:
    return _asked(binary, "-version")


# "ffmpeg version 4.4.2-0ubuntu0.22.04.1 Copyright ..."
_FFMPEG_VERSION = re.compile(r"^ffmpeg version n?(\d+)\.(\d+)")


@functools.lru_cache(maxsize=None)
def constant_rate_flag(binary: str) -> str:
    """What this ffmpeg calls the option that makes the output constant rate.

    `-fps_mode` arrived in 5.1; before it -- Ubuntu 22.04 ships 4.4, which
    refuses the new name outright -- it was `-vsync`, which newer ones are
    dropping. A version that is not a number is a build from git, so new.
    """
    return "-vsync" if _is_before(binary, 5, 1) else "-fps_mode"


@functools.lru_cache(maxsize=None)
def graph_file_flag(binary: str) -> str:
    """And what reads a filter graph out of a file: since 7.0 any option's
    value can be, and the one that was for this has gone."""
    return "-filter_complex_script" if _is_before(binary, 7, 0) else "-/filter_complex"


def _is_before(binary: str, major: int, minor: int) -> bool:
    version = _FFMPEG_VERSION.match(ffmpeg_says_it_is(binary))
    return version is not None and (int(version[1]), int(version[2])) < (major, minor)
