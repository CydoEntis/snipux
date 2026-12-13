"""One ffmpeg grabbing the screen: started, watched, and stopped with its
file finished."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from snipux import platform

# Without it a snipux run as a windowed program flashes a console for
# ffmpeg (`windows/apart.py` says the same).
_CREATE_NO_WINDOW = 0x08000000
_POLL_SECONDS = 0.02


def out_seconds(progress: str) -> float | None:
    """The last `out_time_us` ffmpeg's `-progress` wrote, in seconds: how far
    into the video it has written. None before it has written any."""
    found = None
    for line in progress.splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "out_time_us" and value.strip().lstrip("-").isdigit():
            found = int(value.strip()) / 1_000_000
    return found


class FfmpegRun:
    """`command` running, its errors in `log` and its progress in
    `progress`, both files: nothing is left to fill a pipe nobody reads.
    `popen` and `clock` are swapped by the tests, which never run a real
    ffmpeg."""

    def __init__(self, command: list[str], progress: Path, log: Path, *,
                 popen=subprocess.Popen, clock=time.monotonic, sleep=time.sleep):
        self._command = command
        self._progress = progress
        self._log_path = log
        self._popen = popen
        self._clock = clock
        self._sleep = sleep
        self._process = None
        self._log = None

    def start(self) -> None:
        self._progress.unlink(missing_ok=True)
        self._log = open(self._log_path, "w+b")
        self._process = self._popen(
            self._command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=self._log,
            creationflags=_CREATE_NO_WINDOW if platform.is_windows() else 0,
        )

    def wait_until_writing(self, seconds: float) -> None:
        """Return once ffmpeg has written video; raise, with what it said,
        if it ends first or takes longer than `seconds`."""
        deadline = self._clock() + seconds
        while self._clock() < deadline:
            if self._process.poll() is not None:
                raise RuntimeError(self.said() or f"ffmpeg ended ({self._process.returncode})")
            if self.seconds_written() is not None:
                return
            self._sleep(_POLL_SECONDS)
        self.kill()
        raise RuntimeError(f"ffmpeg wrote nothing in {seconds:g}s")

    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def seconds_written(self) -> float | None:
        try:
            return out_seconds(self._progress.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            return None

    def stop(self, seconds: float) -> bool:
        """`q`, which has ffmpeg finish its file and quit. Whether it did
        within `seconds`; one that did not is killed, its file unfinished."""
        process = self._process
        if process is None:
            return False
        if process.poll() is None:
            try:
                process.stdin.write(b"q")
                process.stdin.flush()
            except (OSError, ValueError):
                pass
            try:
                process.wait(timeout=seconds)
            except subprocess.TimeoutExpired:
                self.kill()
                return False
        self._close()
        return process.returncode == 0

    def kill(self) -> None:
        process = self._process
        if process is not None and process.poll() is None:
            process.kill()
            process.wait()
        self._close()

    def said(self) -> str:
        """The end of what ffmpeg wrote to its log."""
        try:
            text = self._log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        return text.strip()[-300:]

    def forget_files(self) -> None:
        self._close()
        self._progress.unlink(missing_ok=True)
        self._log_path.unlink(missing_ok=True)

    def _close(self) -> None:
        for stream in (getattr(self._process, "stdin", None), self._log):
            try:
                if stream is not None:
                    stream.close()
            except OSError:
                pass
        self._log = None
