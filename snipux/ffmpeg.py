"""The ffmpeg snipux runs, as the recorders use it -- found, never required.

The Windows downloads and the AppImage carry their own, an LGPL build
(packaging/fetch_ffmpeg.py), in an `ffmpeg` folder among the bundle's
libraries; `find_binary()` prefers that one and otherwise takes the first on
`PATH` -- a pip install, the .deb (which only recommends the distribution's)
or a checkout. Where there is neither, everything below says so and a
recording is what Qt alone can make.

GNOME's screencast writes video only and cannot pause, so two things a
Linux recording can do rest on a system ffmpeg: joining the pieces a paused
recording is made of, and capturing the sound that goes with them from
PulseAudio (which PipeWire also serves). Where there is no ffmpeg, both are
greyed with a reason and a recording is what it always was.

`player.system_ffmpeg()` asks the same binary a different question -- can it
encode everything the export menu offers -- so it keeps its own probe. This
one sits below the views, where the recording backends can reach it
(docs/ARCHITECTURE.md: a backend must not import a view).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

# The folder, among a bundle's libraries (`sys._MEIPASS`), that the packaging
# puts ffmpeg in. packaging/windows/snipux.spec and
# packaging/linux/build_appimage.sh spell it too.
BUNDLED_FOLDER = "ffmpeg"
# Either name, rather than asking which OS this is: the folder only ever
# holds the one its download was built for.
_NAMES = ("ffmpeg.exe", "ffmpeg")


def find_binary(which=None, bundle: str | None = None) -> str | None:
    """The ffmpeg to run: the one this download carries, else the first on
    `PATH` (`which`, by default `shutil.which`), else None. `bundle` is the
    bundle's library folder, by default this process's own."""
    return bundled_binary(bundle) or (which or shutil.which)("ffmpeg")


def bundled_binary(bundle: str | None = None) -> str | None:
    """The ffmpeg this download carries, or None for a copy that carries
    none (a checkout, a pip install, the .deb)."""
    root = bundle if bundle is not None else getattr(sys, "_MEIPASS", None)
    if root is None:
        return None
    for name in _NAMES:
        candidate = Path(root) / BUNDLED_FOLDER / name
        if candidate.is_file():
            return str(candidate)
    return None


@dataclass(frozen=True)
class Capabilities:
    """What snipux's ffmpeg can do for a recording."""

    binary: str
    # The `pulse` input device, which is how both the default output's
    # monitor ("what you hear") and the default microphone are captured.
    pulse_input: bool
    # Opus, the one audio codec a GNOME recording's WebM can carry that
    # Ubuntu's ffmpeg is sure to have.
    opus: bool

    @property
    def records_sound(self) -> bool:
        return self.pulse_input and self.opus


_UNPROBED = object()
_probed: "Capabilities | None | object" = _UNPROBED


def probe() -> Capabilities | None:
    """That ffmpeg's capabilities, or None where there is none.

    Probed once per process: two ~100ms subprocesses, and the answer cannot
    change while snipux runs. Never on the path a snip opens along -- the
    first to ask is arming a recording, or its audio menu.
    """
    global _probed
    if _probed is not _UNPROBED:
        return _probed
    _probed = None
    binary = find_binary()
    if binary is None:
        return None
    try:
        devices = _listing(binary, "-devices")
        encoders = _listing(binary, "-encoders")
    except (OSError, subprocess.SubprocessError):
        # A binary that will not answer is one a recording must not rely on.
        return None
    _probed = Capabilities(
        binary=binary,
        pulse_input=_has_input_device(devices, "pulse"),
        opus=" libopus " in encoders,
    )
    return _probed


def reset() -> None:
    """Forget the probe. For tests, which need every world."""
    global _probed
    _probed = _UNPROBED


def _listing(binary: str, flag: str) -> str:
    return subprocess.run(
        [binary, "-hide_banner", flag], capture_output=True, text=True, timeout=10
    ).stdout


def _has_input_device(listing: str, name: str) -> bool:
    """Whether `-devices` lists `name` as one ffmpeg can read from.

    Each row is flags then name -- ` DE pulse  Pulse audio output` -- and
    `D` in the flags is what makes it an input.
    """
    for line in listing.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] == name and "D" in parts[0]:
            return True
    return False
