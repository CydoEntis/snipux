"""The microphone and the computer's sound put into a finished recording as
tracks of their own, beside the mix the recorder wrote.

Qt's recorder writes one audio track, so a recording with both sounds is
written with them mixed (`sound.SystemSound`) and each alone in a WAV beside
it. Once the recorder has finished, a system ffmpeg copies the picture and
the mix and adds the two WAVs, encoded, as the second and third audio
tracks -- `player.tracks.SPLIT_LAYOUT`'s order, the one gpu-screen-recorder
writes on Linux. Without an ffmpeg the recording is the mix alone, as any
recording with both sounds was before.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEventLoop

from snipux import ffmpeg

from .. import lost_sound

# Long enough for hours of sound to be encoded; an ffmpeg that takes longer
# has hung, and the mix is still there.
_TIMEOUT_SECONDS = 600
_POLL_SECONDS = 0.02
# Without it a snipux run as a windowed program flashes a console for
# ffmpeg (`windows_ocr.py` says the same of its helper).
_CREATE_NO_WINDOW = 0x08000000


class SoundsApart:
    """The two files of the recording in progress, if it has both sounds,
    and what became of them. `run` is what runs ffmpeg, swapped by the
    tests: none may run a real one."""

    def __init__(self, run=subprocess.run):
        self._run = run
        self._paths: list[str] = []
        self._warning: str | None = None

    def beside(self, video: str) -> tuple[str, str]:
        """Where the next recording, to `video`, writes each sound."""
        self._paths = [f"{video}.system.wav", f"{video}.mic.wav"]
        self._warning = None
        return self._paths[0], self._paths[1]

    def put_in(self, video: str, sound) -> None:
        """Into `video`, which the recorder has finished, as `sound` -- the
        `SystemSound` that wrote them -- left them: see `put_apart`."""
        paths, self._paths = self._paths, []
        if paths:
            whole = all(wave.whole for wave in sound.apart)
            self._warning = put_apart(video, paths, whole=whole, run=self._run)

    def drop(self) -> None:
        """Delete them: there is no recording to put them in."""
        paths, self._paths = self._paths, []
        for path in paths:
            Path(path).unlink(missing_ok=True)

    def take_warning(self) -> str | None:
        warning, self._warning = self._warning, None
        return warning


def put_apart(video: str, sounds: list[str], *, whole: bool, run=subprocess.run) -> str | None:
    """Add `sounds` -- the computer's WAV, then the microphone's -- to the
    MP4 at `video` as tracks of their own, and delete them. `whole` is
    whether both were written in full. Returns what the user should be told,
    or None.

    Blocks until ffmpeg is done, with the window's events still running so
    the bar can say it is saving.
    """
    try:
        capabilities = ffmpeg.probe()
        if capabilities is None:
            return None
        if not whole or not _remuxed(capabilities.binary, video, sounds, run):
            return lost_sound.not_apart()
        return None
    finally:
        for sound in sounds:
            Path(sound).unlink(missing_ok=True)


def _remuxed(binary: str, video: str, sounds: list[str], run) -> bool:
    made = f"{video}.tracks.mp4"
    command = [
        binary, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-i", video, *[part for sound in sounds for part in ("-i", sound)],
        "-map", "0:v:0", "-map", "0:a:0", "-map", "1:a:0", "-map", "2:a:0",
        # The picture and the mix as they are; each sound alone in AAC, as
        # the mix is, so the file plays wherever it did.
        "-c", "copy", "-c:a:1", "aac", "-c:a:2", "aac", "-b:a", "128k",
        made,
    ]
    result = _run_with_events(command, run)
    if result is None or result.returncode != 0:
        detail = "" if result is None else result.stderr.strip()[-300:]
        print(f"Note: could not add the separate sounds to {video}: {detail or 'no answer'}")
        Path(made).unlink(missing_ok=True)
        return False
    try:
        os.replace(made, video)
    except OSError as exc:
        print(f"Note: could not add the separate sounds to {video}: {exc}")
        Path(made).unlink(missing_ok=True)
        return False
    return True


def _run_with_events(command: list[str], run):
    """`run(command)`'s result, or None if it raised, run on a thread of its
    own while this one goes on handling events."""
    outcome = []

    def work():
        try:
            outcome.append(run(
                command, capture_output=True, text=True, timeout=_TIMEOUT_SECONDS,
                creationflags=_CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            ))
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"Note: ffmpeg could not be run: {exc}")

    worker = threading.Thread(target=work, name="snipux-apart", daemon=True)
    worker.start()
    app = QCoreApplication.instance()
    while worker.is_alive():
        if app is not None:
            app.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        time.sleep(_POLL_SECONDS)
    return outcome[0] if outcome else None
