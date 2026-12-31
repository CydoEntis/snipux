"""snipux's ffmpeg, if there is one that can encode what the menu offers.

snipux works without ffmpeg. It *uses* one -- the one its download carries,
else one on the system (`snipux.ffmpeg.find_binary`) -- because the
difference is large and visible: with it, "Export MP4" is real H.264 that
plays in a browser, and GIF and trimmed WebM become possible at all.
Without it everything still works, one codec down. Detected at runtime,
verified by asking the binary what it can encode, and cached -- never
assumed from its presence, since a minimal build may carry none of the
encoders that matter.
"""

from __future__ import annotations

import functools
import re
import subprocess

from snipux import ffmpeg

# Software H.264, best first. x264 is GPL, so the LGPL ffmpeg snipux's
# downloads carry has only Cisco's OpenH264; a distribution's usually has
# both.
H264_ENCODERS = ("libx264", "libopenh264")
_FFMPEG_NEEDS = ("libvpx-vp9", "gif")


@functools.lru_cache(maxsize=None)
def system_ffmpeg() -> str | None:
    """Path to an ffmpeg that can encode what the menu offers, or None.

    Probed once per process. `-encoders` is a ~100ms subprocess and the
    answer cannot change while snipux runs, so paying for it lazily on the
    first export or menu open costs nothing at startup.
    """
    binary = ffmpeg.find_binary()
    if binary is None:
        return None
    # A binary that will not answer is a binary we will not rely on.
    listing = _encoders(binary)
    if _h264_in(listing) is None:
        return None
    return binary if all(f" {name} " in listing for name in _FFMPEG_NEEDS) else None


def ask_ahead() -> None:
    """Everything an export asks it, for the answers to be there."""
    binary = system_ffmpeg()
    if binary is not None:
        constant_rate_flag(binary)
        graph_file_flag(binary)


def h264_encoder(binary: str) -> str:
    """The software H.264 encoder `binary` has, best first: x264 where it
    cannot say, as every ffmpeg that is not an LGPL build has it."""
    return _h264_in(_encoders(binary)) or H264_ENCODERS[0]


def _h264_in(listing: str) -> str | None:
    return next((name for name in H264_ENCODERS if f" {name} " in listing), None)


@functools.lru_cache(maxsize=None)
def _encoders(binary: str) -> str:
    return _asked(binary, "-encoders")


# Only Windows has it, and would open a console otherwise.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _asked(binary: str, question: str) -> str:
    try:
        return subprocess.run(
            [binary, "-hide_banner", question], capture_output=True, text=True, timeout=10,
            stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


@functools.lru_cache(maxsize=None)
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
