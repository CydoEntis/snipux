"""Recording a GNOME recording's sound beside it, with the system ffmpeg."""

from __future__ import annotations

import re
import signal
import subprocess
import threading

from ..options import AUDIO_MIC, AUDIO_SYSTEM

# The wall-clock time of a PulseAudio input's first sample, as ffmpeg reports
# it when it opens the device: "Duration: N/A, start: 1790007196.188887".
_PULSE_INPUT_START = re.compile(r"Duration: N/A, start: (\d{9,}\.\d+)")


class PulseAudioCapture:
    """One piece of a GNOME recording's sound, taken by the system ffmpeg.

    GNOME's screencast records no audio at all, so the sound is recorded
    beside it -- the default output's monitor for "system", the default
    input for "mic", both through PulseAudio, which PipeWire also serves --
    and joined to the video when the recording stops.

    The join has to know when the first sample was taken, to line the sound
    up with a video that started a few hundred milliseconds later. ffmpeg's
    PulseAudio input stamps its samples with the wall clock, less the
    server's own latency, and reports the first one as the input's `start:`
    as it opens -- which is the answer, read from stderr. Its progress lines
    are the fallback: when each arrives, less how much it says it has
    written. They arrive late by however long the pipe held them, so they
    run late -- measured against a reference capture of the same sink, the
    progress estimate put the sound 32ms behind the picture.
    """

    DEVICES = {AUDIO_SYSTEM: "@DEFAULT_MONITOR@", AUDIO_MIC: "@DEFAULT_SOURCE@"}

    def __init__(
        self, binary: str, source: str, path: str, *, popen, clock, microphone: str = ""
    ):
        self.path = path
        self.source = source
        device = self.DEVICES[source]
        if source == AUDIO_MIC and microphone:
            device = microphone
        self._command = [
            binary, "-hide_banner", "-loglevel", "info", "-nostats", "-nostdin", "-y",
            "-f", "pulse", "-i", device,
            "-c:a", "libopus", "-b:a", "128k",
            "-progress", "pipe:1", "-stats_period", "0.1",
            path,
        ]
        self._popen = popen
        self._clock = clock
        self._process = None
        self._gave_up = False
        self._readers: list[threading.Thread] = []
        self._lock = threading.Lock()
        self._started_at: float | None = None
        self._input_start: float | None = None

    def start(self) -> None:
        self._process = self._popen(
            self._command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
        self._readers = [
            threading.Thread(target=self._read_progress, daemon=True),
            threading.Thread(target=self._read_input_start, daemon=True),
        ]
        for reader in self._readers:
            reader.start()

    def _read_input_start(self) -> None:
        # Read to the end whatever is found, so ffmpeg never blocks on a
        # full stderr pipe.
        for line in self._process.stderr:
            match = _PULSE_INPUT_START.search(line)
            if match is not None:
                with self._lock:
                    if self._input_start is None:
                        self._input_start = float(match.group(1))

    def _read_progress(self) -> None:
        for line in self._process.stdout:
            key, _, value = line.strip().partition("=")
            if key != "out_time_us":
                continue
            try:
                written_us = int(value)
            except ValueError:
                continue
            if written_us <= 0:
                continue
            estimate = self._clock() - written_us / 1_000_000
            with self._lock:
                if self._started_at is None or estimate < self._started_at:
                    self._started_at = estimate

    def started_at(self) -> float | None:
        """Wall-clock time of the first sample, or None if none was written."""
        with self._lock:
            return self._input_start if self._input_start is not None else self._started_at

    @property
    def ended_early(self) -> bool:
        """Whether it stopped recording before it was told to: no server,
        no such device, or one that went away."""
        process = self._process
        return self._gave_up or (process is not None and process.poll() is not None)

    def stop(self) -> None:
        """End the capture the way ffmpeg finishes a file cleanly: SIGINT,
        not a kill, which would leave the container unfinished."""
        self._gave_up = self.ended_early
        process, self._process = self._process, None
        if process is None:
            return
        if process.poll() is None:
            process.send_signal(signal.SIGINT)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        for reader in self._readers:
            reader.join(timeout=1)
