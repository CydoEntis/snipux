"""Instant replay with gpu-screen-recorder's own replay mode.

It keeps the last `-r` seconds itself, on disk in the folder it is given
(`-replay-storage disk`, gpu-screen-recorder 5.0 and later), and writes them
out as one MP4 in that folder on SIGUSR1. Encoding is the GPU's, as for a
normal recording.
"""

from __future__ import annotations

import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from snipux.i18n import tr
from snipux.recording import AUDIO_BOTH, AUDIO_MIC, AUDIO_SYSTEM, mp4_is_finalised
from snipux.recording import gsr_launcher
from snipux.recording.gpu_screen_recorder import GpuScreenRecorderBackend, region_argument
from snipux.recording.gsr_launcher import GsrLauncher

from .buffer import Joined, ReplayBuffer, ReplayError, ReplayTarget, Snapshot
from .choices import ReplaySettings, output_size, video_kbps

# Looked up, not named: Windows' `signal` has neither, and this module is
# imported there too, by tests with the platform faked.
_SAVE_SIGNAL = getattr(signal, "SIGUSR1", None)
_STOP_SIGNAL = signal.SIGINT
# How long a recorder that will not start takes to say so.
_START_SECONDS = 1.0
# Writing out an hour from disk is a copy, not an encode, but a slow disk
# still takes a while.
_SAVE_SECONDS = 120.0
_POLL_SECONDS = 0.1


class GsrReplayBuffer(ReplayBuffer):
    # A child process and files: nothing here belongs to a thread.
    off_thread = True
    # A second gpu-screen-recorder for a normal recording runs beside it.
    clashes_with_recording = False

    def __init__(
        self, *, popen=subprocess.Popen, which=None, clock=time.monotonic, sleep=time.sleep
    ):
        self._recorder = GpuScreenRecorderBackend(which=which)
        self._launcher = GsrLauncher(which or shutil.which)
        self._flatpak = False
        self._popen = popen
        self._clock = clock
        self._sleep = sleep
        self._process = None
        self._stderr = None
        self._folder: Path | None = None
        self._target: ReplayTarget | None = None
        self._keep = 0
        self._started_at = 0.0
        self._saves = 0

    def name(self) -> str:
        return "gpu-screen-recorder"

    def is_available(self) -> bool:
        return self._recorder.is_available() and _SAVE_SIGNAL is not None

    def unavailable_reason(self) -> str | None:
        return self._recorder.unavailable_reason()

    def command(
        self, launch: list[str], settings: ReplaySettings, target: ReplayTarget, folder: Path
    ) -> list[str]:
        size = output_size(settings.resolution, target.native_px)
        command = [
            *launch,
            "-w", region_argument(target.rect),
            "-c", "mp4",
            "-r", str(settings.keep_seconds),
            "-replay-storage", "disk",
            "-k", "auto",
            "-f", str(settings.frame_rate),
            "-fm", "cfr",
            "-fallback-cpu-encoding", "yes",
            "-cursor", "yes" if settings.draw_cursor else "no",
            "-s", f"{size[0]}x{size[1]}",
            "-bm", "cbr",
            "-q", str(video_kbps(settings.quality, settings.frame_rate, size)),
        ]
        tracks = _audio_tracks(settings)
        for track in tracks:
            command += ["-a", track]
        if tracks:
            command += ["-ac", "aac"]
        return [*command, "-o", str(folder)]

    def start(self, settings: ReplaySettings, target: ReplayTarget, folder: Path) -> None:
        launch = self._launcher.prefix(folder)
        if launch is None:
            raise ReplayError(self.unavailable_reason() or "gpu-screen-recorder is missing")
        folder.mkdir(parents=True, exist_ok=True)
        self._flatpak = self._launcher.is_flatpak()
        self._stderr = tempfile.TemporaryFile(mode="w+")
        self._process = self._popen(
            self.command(launch, settings, target, folder),
            stdout=subprocess.DEVNULL, stderr=self._stderr, text=True,
        )
        self._folder, self._target, self._keep = folder, target, settings.keep_seconds
        self._started_at = self._clock()
        self._fail_if_it_ends_within(_START_SECONDS)

    def _fail_if_it_ends_within(self, seconds: float) -> None:
        deadline = self._clock() + seconds
        while self._clock() < deadline:
            if self._process.poll() is not None:
                said = self._said()
                self._forget()
                raise ReplayError(tr("gpu-screen-recorder stopped at once") + said)
            self._sleep(_POLL_SECONDS)

    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def buffered_seconds(self) -> float:
        if self._process is None:
            return 0.0
        return min(self._clock() - self._started_at, float(self._keep))

    def snapshot(self) -> Snapshot:
        if not self.is_running():
            raise ReplayError(tr("Instant replay is not running."))
        seconds = self.buffered_seconds()
        before = set(self._folder.glob("*.mp4"))
        gsr_launcher.send_signal(self._process, _SAVE_SIGNAL, self._flatpak)
        saved = self._wait_for_save(before)
        self._saves += 1
        kept = self._folder / f"saving-{self._saves}"
        kept.mkdir()
        moved = kept / f"replay{saved.suffix}"
        saved.rename(moved)
        return Snapshot([moved], [seconds], kept, "mp4", self._target)

    def _wait_for_save(self, before: set[Path]) -> Path:
        deadline = self._clock() + _SAVE_SECONDS
        while self._clock() < deadline:
            for found in sorted(set(self._folder.glob("*.mp4")) - before):
                if mp4_is_finalised(str(found)):
                    return found
            if self._process.poll() is not None:
                raise ReplayError(tr("gpu-screen-recorder stopped while saving") + self._said())
            self._sleep(_POLL_SECONDS)
        raise ReplayError(tr("gpu-screen-recorder did not write the replay in time"))

    def join(self, snapshot: Snapshot, seconds: float) -> Joined:
        """It is one file already; what is more than asked for is cut off
        later, with the crop, by the editor's export."""
        return Joined(snapshot.files[0], max(0.0, snapshot.total_seconds - seconds))

    def stop(self) -> None:
        """SIGINT ends a replay without writing anything."""
        process = self._process
        self._forget()
        if process is None or process.poll() is not None:
            return
        gsr_launcher.send_signal(process, _STOP_SIGNAL, self._flatpak)
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

    def _said(self) -> str:
        if self._stderr is None:
            return ""
        try:
            self._stderr.seek(0)
            detail = self._stderr.read().strip()
        except (OSError, ValueError):
            return ""
        return f": {detail[-300:]}" if detail else ""

    def _forget(self) -> None:
        if self._stderr is not None:
            self._stderr.close()
        self._process = self._stderr = None


def _audio_tracks(settings: ReplaySettings) -> list[str]:
    """As a normal recording has them (`GpuScreenRecorderBackend`)."""
    system = "default_output"
    microphone = settings.microphone or "default_input"
    return {
        AUDIO_SYSTEM: [system],
        AUDIO_MIC: [microphone],
        AUDIO_BOTH: [f"{system}|{microphone}", system, microphone],
    }.get(settings.sound, [])
