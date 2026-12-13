"""Which graphics card encoders the system ffmpeg can really use here.

Asked once per session, on a thread of its own: listing ffmpeg's encoders
says what it was built with, not what this machine has, so each listed one
is tried for real -- five frames of the first monitor, thrown away
(`command.trial_command`). That takes about a second, which is why nothing
waits for it but a recording that is about to use it.
"""

from __future__ import annotations

import subprocess
import threading
from dataclasses import dataclass

from snipux import ffmpeg, platform

from .command import trial_command
from .encoders import Encoder, has_filter, listed

_CREATE_NO_WINDOW = 0x08000000
# A trial that takes longer has hung; the card is not one to rely on.
_TRIAL_SECONDS = 15


@dataclass(frozen=True)
class Found:
    """`binary` is the system ffmpeg, or None; `encoders` the ones that
    worked, in trying order; `scales` whether it has `scale_d3d11`."""

    binary: str | None
    encoders: tuple[Encoder, ...] = ()
    scales: bool = False

    @property
    def usable(self) -> bool:
        return self.binary is not None and bool(self.encoders)


def _run(command: list[str], timeout: float):
    return subprocess.run(
        command, capture_output=True, text=True, timeout=timeout,
        creationflags=_CREATE_NO_WINDOW if platform.is_windows() else 0,
    )


def _system_ffmpeg() -> str | None:
    found = ffmpeg.probe()
    return None if found is None else found.binary


def find(binary_of=_system_ffmpeg, run=_run) -> Found:
    """What works, found now. Nothing here raises."""
    binary = binary_of()
    if binary is None:
        return Found(None)
    try:
        encoders = run([binary, "-hide_banner", "-encoders"], _TRIAL_SECONDS).stdout
        filters = run([binary, "-hide_banner", "-filters"], _TRIAL_SECONDS).stdout
    except (OSError, subprocess.SubprocessError):
        return Found(binary)
    working = tuple(encoder for encoder in listed(encoders) if _works(binary, encoder, run))
    return Found(binary, working, has_filter(filters, "scale_d3d11"))


def _works(binary: str, encoder: Encoder, run) -> bool:
    try:
        result = run(trial_command(binary, encoder), _TRIAL_SECONDS)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"Note: ffmpeg could not try {encoder.codec}: {exc}")
        return False
    if result.returncode != 0:
        said = (result.stderr or "").strip()[-200:]
        print(f"Note: {encoder.codec} does not work here: {said}")
    return result.returncode == 0


class _Probe:
    """The one answer for the session, and the thread finding it."""

    def __init__(self):
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._found: Found | None = None
        self._started = False

    def start(self, finder) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
        threading.Thread(
            target=self._find, args=(finder,), name="snipux-ffmpeg-probe", daemon=True
        ).start()

    def result(self, wait: float = 0.0) -> Found | None:
        """The answer, waiting up to `wait` seconds for it; None until then."""
        self._done.wait(wait)
        return self._found

    def _find(self, finder) -> None:
        try:
            self._found = finder()
        except Exception as exc:  # noqa: BLE001 - an answer must come
            print(f"Note: could not find out what ffmpeg can record with: {exc}")
            self._found = Found(None)
        self._done.set()


_probe = _Probe()
# What `start()` finds out with, unless told otherwise; the tests' to swap.
default_finder = find


def start(finder=None) -> None:
    """Begin finding out, if nothing has yet. Returns at once."""
    _probe.start(finder or default_finder)


def result(wait: float = 0.0) -> Found | None:
    return _probe.result(wait)


def reset() -> None:
    """Forget the answer. For tests, which need every world."""
    global _probe
    _probe = _Probe()
