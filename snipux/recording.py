"""Recording-backend interface: `RecordingBackend` and `RecorderRegistry`.

Mirrors `capture.py`'s `CaptureBackend`/`BackendRegistry` pattern rather
than inventing a second one, per `docs/design/recording.md`'s ticket 1: try
backends in order, collect every failure, report them together, never let
one failure stop the next (CLAUDE.md's "a backend that fails must not stop
the next one" applies here too). Recording is stateful -- started and
stopped, not produced in one call -- so `start()`/`stop()` replace
`capture()`, but the try/collect/raise shape is unchanged. Linux tries
`GpuScreenRecorderBackend` and `GnomeScreencastBackend`; Windows registers
`WindowsRecorderBackend` behind the same platform seam.
"""

from __future__ import annotations

import json
import os
import posixpath
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import (
    QCoreApplication,
    QObject,
    QRect,
    QRectF,
    Qt,
    QThread,
    QUrl,
)
from PyQt6.QtGui import QGuiApplication, QImage
from PyQt6.QtMultimedia import (
    QAudioInput,
    QMediaCaptureSession,
    QMediaDevices,
    QMediaFormat,
    QMediaRecorder,
    QScreenCapture,
    QVideoFrame,
    QVideoFrameFormat,
    QVideoFrameInput,
    QVideoSink,
)

from . import ffmpeg, platform


def _jeepney():
    """The jeepney module, imported the first time D-Bus is actually used.

    Not at the top of the file: this module is imported on every platform
    and jeepney speaks a bus only Linux has, so Windows paid for the import
    (5-6ms measured, more with its blocking I/O) at every start and never
    called it.
    """
    import jeepney

    return jeepney


def open_dbus_connection(bus: str = "SESSION"):
    """jeepney's blocking `open_dbus_connection`, imported on first use for
    the reason `_jeepney()` gives.

    A function of this module's own, rather than the import it used to be,
    so every caller still goes through one name here -- which is the name
    the tests replace to keep a real session bus out of them.
    """
    from jeepney.io.blocking import open_dbus_connection as open_connection

    return open_connection(bus=bus)


# The recording bar's audio choices, by the identifiers
# `design.tokens.AUDIO_SOURCES` gives them. Named here too because this is
# the module that has to act on them, and it must not import the design
# package to find out what "mic" means.
AUDIO_OFF = "off"
AUDIO_MIC = "mic"
AUDIO_SYSTEM = "system"


@dataclass(frozen=True)
class RecordingOptions:
    """The two Settings choices a recorder acts on.

    Handed in by whoever starts the recording rather than read here: this
    module is a backend, and `config.json` belongs to `setup_desktop`,
    which a backend has no business importing. The defaults are the
    Settings window's own -- `tokens.RECORDING_FRAME_RATE_DEFAULT`, cursor
    drawn -- repeated because this module does not import the design
    package either.
    """

    frame_rate: int = 30
    draw_cursor: bool = True


class RecordingBackend(ABC):
    """A way of recording a region of the virtual desktop on a particular
    session type."""

    # What the next `start()` records with. Set through `set_options()`
    # for the same reason `audio_source` below is set rather than passed:
    # `start()` keeps its two arguments, and a backend with no use for an
    # option never reads it.
    options: RecordingOptions = RecordingOptions()

    def set_options(self, options: RecordingOptions) -> None:
        self.options = options

    # Which of the bar's audio sources the next `start()` should record.
    # Set through `set_audio_source()` rather than a `start()` argument, so
    # a backend with no audio route at all (GNOME's screencast) keeps the
    # two-argument `start()` it already has and simply never reads this.
    audio_source: str = AUDIO_OFF

    def set_audio_source(self, source: str) -> None:
        self.audio_source = source

    @abstractmethod
    def name(self) -> str:
        """A short, human-readable identifier, e.g. 'gnome-screencast'."""

    @abstractmethod
    def is_available(self) -> bool:
        """Whether this backend can plausibly run in the current session."""

    def unavailable_reason(self) -> str | None:
        """Why `is_available()` is False, or None if it is True.

        Kept as a separate accessor rather than folded into
        `is_available()` so `RecorderRegistry.available()`'s filter stays a
        plain boolean check -- same reason `CaptureBackend` keeps it
        separate.
        """
        return None

    # Whether `start()` may be called from a worker thread. Off by default,
    # and deliberately opt-in: a backend built out of QObjects cannot, since
    # a QMediaRecorder created on one thread refuses everything from
    # another -- "Operation not permitted", the same wall the player's
    # exporter hit. Only a backend whose start() touches nothing but a
    # socket may say True.
    #
    # `app.AppController` runs the start off the UI thread when every
    # available backend allows it, because GNOME's ScreencastArea blocks
    # for ~500ms and froze the window for all of it. That is a measured fix
    # for one backend, not a property to assume of the next one.
    starts_off_thread: bool = False

    @abstractmethod
    def start(self, rect: QRectF | None, path: str) -> str:
        """Begin recording to `path`: `rect` (absolute logical coordinates)
        if given, or the whole virtual desktop when `rect` is None.

        Returns the path actually written, which is not always `path`: on
        GNOME, Shell picks the container and renames to suit it, so `path`
        is a request and the return value is the answer. Callers must keep
        what comes back -- it is the only file that will exist when
        `stop()` returns.
        """

    # Whether `stop()` can take long enough to freeze the window, and is
    # safe to call from a worker thread so it need not. Opt-in for the same
    # reason `starts_off_thread` is: the Windows recorder is QObjects that
    # belong to the UI thread, and its stop is tens of milliseconds anyway.
    # `app.AppController` asks the backend that is actually recording, and
    # keeps the bar on "Saving…" with the event loop alive until it returns.
    stops_off_thread: bool = False

    @abstractmethod
    def stop(self) -> None:
        """End a recording started by this backend's `start()`."""

    # Whether this backend can pause a running recording and resume it
    # later into the same file, the paused time simply absent rather than a
    # frozen still stretched over it. Off by default, the same shape
    # `starts_off_thread` already takes for a capability a new platform
    # must not claim silently -- `RecordingBar` greys its Pause control,
    # with `pause_unavailable_reason()` below, wherever this is False.
    # `GnomeScreencastBackend` leaves it at the default:
    # `org.gnome.Shell.Screencast` has no pause call at all, so Linux pause
    # is pieces recorded separately and joined with the system ffmpeg on
    # stop (#93), not this.
    can_pause: bool = False

    def is_running(self) -> bool:
        """False once a recording that was started has ended by itself --
        its recorder crashed, or was killed. True otherwise, including
        before `start()`: only a backend that can tell says no.

        Asked on every tick of a recording, so it must not block.
        """
        return True

    def take_warning(self) -> str | None:
        """Something the user should be told about a recording that is still
        worth having -- its sound failed, say -- or None. Said once: the
        next call is about the next thing.

        Asked on every tick and after `stop()`, so it must not block.
        """
        return None

    def pause_unavailable_reason(self) -> str | None:
        """Why `can_pause` is False, for the bar's greyed Pause control to
        carry -- the same "an option that cannot work says why" rule
        `Platform.audio_unavailable_reason()` already follows. None when
        `can_pause` is True, since there is nothing to explain.
        """
        return None if self.can_pause else f"{self.name()} cannot pause a recording"

    def pause(self) -> bool:
        """Pause the recording in progress and report whether it actually
        did -- checked rather than assumed because Qt's own `pause()` is
        allowed to do nothing where a backend beneath it cannot pause it.

        Only ever called when `can_pause` is True: a backend that declares
        it cannot pause has no reason to override this, so the default
        just says so.
        """
        raise NotImplementedError(f"{self.name()} cannot pause a recording")

    def resume(self) -> None:
        """Resume a recording paused by this backend's `pause()`; see its
        docstring."""
        raise NotImplementedError(f"{self.name()} cannot resume a recording")

    def discard(self) -> None:
        """End the recording to throw it away.

        By default just `stop()`, leaving the caller to delete the one file.
        A backend that writes more than one overrides it to delete them all,
        rather than join pieces only for the result to be deleted -- and so
        a join that fails cannot leave pieces of a discarded take behind.
        """
        self.stop()


class RecordingPartsError(RuntimeError):
    """`stop()` could not join a recording's pieces into one file.

    Carries every piece, in order, each a playable recording of its own, so
    the caller can keep them: a recording is never lost to a failed join.
    `sound` is what was recorded beside them, where there was any.
    """

    def __init__(self, message: str, parts: list[str], sound: list[str] | None = None):
        super().__init__(message)
        self.parts = list(parts)
        self.sound = list(sound or [])


def _platform_name() -> str:
    """Human-readable platform name for `RecordingError`'s message.

    Deliberately not `capture.py`'s `_missing_backend_advice()` or
    `detect_session_type()`: that function's shape is Linux-package-advice
    specific ("install grim via apt"), and there is no such fix for
    recording on any platform yet -- this ticket adds no backend at all.
    Naming the platform is the honest thing `RecordingError` can say
    instead.
    """
    # Anything that is neither Windows nor macOS has always read as Linux
    # here; `os_name()` would name it by its raw `sys.platform` instead.
    name = platform.os_name()
    return name if name in ("Windows", "macOS") else "Linux"


class RecordingError(Exception):
    """Raised by `RecorderRegistry.start()` when every backend fails.

    Carries every `(backend_name, exception)` pair collected along the way,
    not just the last one, same as `CaptureError`, per CLAUDE.md's "a
    backend that fails must not stop the next one". `failures` is empty
    specifically when no backend was even available to try. Unlike
    `CaptureError`, that case cannot fall back to package-install advice --
    there is no such fix for recording yet -- so instead it names the
    platform and, given `unavailable` (name, reason) pairs from
    `RecorderRegistry.unavailable()`, enumerates every registered backend
    and why it couldn't be tried. With no backends registered at all (a
    bare, freshly-constructed registry -- this ticket's own end state),
    `unavailable` is itself empty and the message falls back to just the
    platform sentence, since there is nothing to enumerate.
    """

    def __init__(
        self,
        failures: "list[tuple[str, Exception]] | str",
        unavailable: list[tuple[str, str | None]] | None = None,
    ):
        if isinstance(failures, str):
            # `RecordingError("the display is locked")` is the obvious thing
            # to write, and a backend author will write it -- the Windows
            # and macOS recorders are the next ones to exist. Without this
            # the string is iterated as a list of (name, exception) pairs
            # and the *exception constructor* raises ValueError, burying
            # whatever actually went wrong.
            self.failures = []
            self.unavailable = unavailable or []
            super().__init__(failures)
            return

        self.failures = failures
        self.unavailable = unavailable or []
        if not failures:
            platform_name = _platform_name()
            if not self.unavailable:
                super().__init__(f"no recording backend is available on {platform_name}")
                return
            tried = "; ".join(f"{name}: {reason}" for name, reason in self.unavailable)
            super().__init__(
                f"no recording backend is available on {platform_name} (tried: {tried})"
            )
            return
        summary = "; ".join(f"{name}: {exc}" for name, exc in failures)
        super().__init__(f"all recording backends failed: {summary}")


class RecorderRegistry:
    """An ordered collection of `RecordingBackend`s, tried in order."""

    def __init__(self, backends: list[RecordingBackend] | None = None):
        self._backends = list(backends) if backends else []

    def __iter__(self):
        return iter(self._backends)

    def __len__(self) -> int:
        return len(self._backends)

    def add(self, backend: RecordingBackend) -> None:
        self._backends.append(backend)

    def available(self) -> list[RecordingBackend]:
        """Backends whose `is_available()` is True, in registration order."""
        return [b for b in self._backends if b.is_available()]

    def unavailable(self) -> list[tuple[str, str | None]]:
        """Name and `unavailable_reason()` for every registered backend
        *not* in `available()`, in registration order.

        `capture.py` has no equivalent of this -- `CaptureError` doesn't
        need one, since it falls back to session-type advice instead. This
        is what lets `RecordingError` report "which were tried and why"
        even when `available()` is empty and `start()`'s loop below never
        runs: without it, nothing in this module still knows about the
        unavailable backends by the time `RecordingError` is constructed.
        """
        return [(b.name(), b.unavailable_reason()) for b in self._backends if not b.is_available()]

    def start(
        self,
        rect: QRectF | None,
        path: str,
        audio_source: str = AUDIO_OFF,
        options: RecordingOptions | None = None,
    ) -> tuple[RecordingBackend, str]:
        """Try available backends in order; return the first that starts
        recording `rect` (or the whole virtual desktop, when `rect` is
        None) to `path` successfully.

        Unlike `BackendRegistry.capture()`, which hands back the value a
        backend produced, this hands back *which backend* started, paired
        with the path it is actually writing -- recording is stateful, so
        the caller needs the backend to call `.stop()` later, and the path
        because a backend may not have honoured the one it was given (see
        `RecordingBackend.start()`). Returning them together makes the
        second impossible to forget. A backend raising in `start()` does not stop the
        next one from being tried. If every available backend fails, raises
        `RecordingError` carrying all collected failures. Always passes
        `unavailable=self.unavailable()` too, so a caller catching
        `RecordingError` never has to call back into the registry to see
        which backends existed and why each was unavailable -- both are
        already on the exception, whether `failures` ended up empty or not.

        `options` is the caller's frame rate and cursor choice, read by it
        for each recording so a change in Settings takes effect on the next
        one. Left out, a backend keeps the options it already has.
        """
        failures: list[tuple[str, Exception]] = []
        for backend in self.available():
            try:
                backend.set_audio_source(audio_source)
                if options is not None:
                    backend.set_options(options)
                return backend, backend.start(rect, path)
            except Exception as exc:  # noqa: BLE001 - collected, not swallowed
                failures.append((backend.name(), exc))
        raise RecordingError(failures, unavailable=self.unavailable())


class _PulseAudioCapture:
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

    def __init__(self, binary: str, source: str, path: str, *, popen, clock):
        self.path = path
        self._command = [
            binary, "-hide_banner", "-loglevel", "info", "-nostats", "-nostdin", "-y",
            "-f", "pulse", "-i", self.DEVICES[source],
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


@dataclass
class _Piece:
    """One stretch of a GNOME recording between a start or resume and the
    next pause or stop: Shell's video file, when it began, and its sound."""

    video: str
    started_at: float
    audio: _PulseAudioCapture | None = None


# The wall-clock time of a PulseAudio input's first sample, as ffmpeg reports
# it when it opens the device: "Duration: N/A, start: 1790007196.188887".
_PULSE_INPUT_START = re.compile(r"Duration: N/A, start: (\d{9,}\.\d+)")

# `ffmpeg -i`'s own report of a file's length, read without ffprobe, which
# is not always installed beside it.
_DURATION = re.compile(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)")


def _linux_install_hint(package: str) -> str:
    """A package-manager-specific command, with a portable fallback."""
    if shutil.which("pacman"):
        return f"sudo pacman -S {package}"
    if shutil.which("apt-get"):
        return f"sudo apt install {package}"
    if shutil.which("dnf"):
        return f"sudo dnf install {package}"
    return f"install the {package} package"


# gpu-screen-recorder's pause/resume toggle. Looked up rather than named:
# Windows' `signal` has no SIGUSR2, and this module is imported there too
# (its tests run on the Windows runner with the platform faked).
_GSR_PAUSE_SIGNAL = getattr(signal, "SIGUSR2", None)


class GpuScreenRecorderBackend(RecordingBackend):
    """Record a Wayland region with gpu-screen-recorder.

    The selected rectangle is already in compositor-logical coordinates,
    exactly the coordinate space gpu-screen-recorder's region target consumes.
    No second picker is opened after Snipux's frozen-frame choice.
    """

    starts_off_thread = True
    # stop() waits up to five seconds for the recorder to close its file,
    # and touches nothing but the child process.
    stops_off_thread = True
    # gpu-screen-recorder pauses and resumes in place on SIGUSR2, writing
    # nothing while paused, so the time is absent from the one file rather
    # than a still frame held across it. Measured on Omarchy: 2s recorded,
    # 2s paused, 2s recorded came back as a 3.6s video.
    can_pause = True

    def __init__(
        self,
        *,
        popen=subprocess.Popen,
        run=subprocess.run,
        which=None,
        clock=time.monotonic,
    ):
        self._popen = popen
        self._run = run
        self._which = which or shutil.which
        self._clock = clock
        self._process = None
        self._path: str | None = None
        self._stderr = None
        self._paused = False

    def name(self) -> str:
        return "gpu-screen-recorder"

    def is_available(self) -> bool:
        return (
            os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
            and self._which("gpu-screen-recorder") is not None
        )

    def unavailable_reason(self) -> str | None:
        if os.environ.get("XDG_SESSION_TYPE", "").lower() != "wayland":
            return "not a Wayland session"
        if self._which("gpu-screen-recorder") is None:
            return (
                "gpu-screen-recorder not found; install it with `"
                + _linux_install_hint("gpu-screen-recorder")
                + "`"
            )
        return None

    @staticmethod
    def _region(rect: QRectF) -> str:
        left = round(rect.left())
        top = round(rect.top())
        right = round(rect.left() + rect.width())
        bottom = round(rect.top() + rect.height())
        return f"{right - left}x{bottom - top}+{left}+{top}"

    def _hyprland_focused_monitor(self) -> str | None:
        """The output Omarchy records for its full-screen action."""
        if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
            return None
        try:
            result = self._run(
                ["hyprctl", "monitors", "-j"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if result.returncode != 0:
                return None
            monitors = json.loads(result.stdout)
            for monitor in monitors:
                if monitor.get("focused") and monitor.get("name"):
                    return str(monitor["name"])
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            return None
        return None

    def _target_arguments(self, rect: QRectF | None) -> list[str]:
        if rect is None:
            monitor = self._hyprland_focused_monitor()
            if monitor is not None:
                return ["-w", monitor]
            # Other Wayland compositors expose no common monitor geometry API.
            return ["-w", "portal"]
        return ["-w", self._region(rect)]

    def start(self, rect: QRectF | None, path: str) -> str:
        binary = self._which("gpu-screen-recorder")
        if binary is None:
            raise RuntimeError("gpu-screen-recorder disappeared from PATH")
        if self._process is not None:
            raise RuntimeError("gpu-screen-recorder: a recording is already running")

        command = [
            binary,
            *self._target_arguments(rect),
            "-k", "auto",
            "-f", str(self.options.frame_rate),
            "-fm", "cfr",
            "-fallback-cpu-encoding", "yes",
            "-cursor", "yes" if self.options.draw_cursor else "no",
        ]
        if self.audio_source in (AUDIO_SYSTEM, AUDIO_MIC):
            device = "default_output" if self.audio_source == AUDIO_SYSTEM else "default_input"
            command += ["-a", device, "-ac", "aac"]
        command += ["-o", path]

        # AppController reserves the name as an empty tempfile. Removing that
        # placeholder lets file creation prove the recorder really started.
        Path(path).unlink(missing_ok=True)
        stderr = tempfile.TemporaryFile(mode="w+")
        process = self._popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=stderr,
            text=True,
        )
        deadline = self._clock() + 5
        while self._clock() < deadline:
            returncode = process.poll()
            if returncode is not None:
                stderr.seek(0)
                detail = stderr.read().strip()
                stderr.close()
                raise RuntimeError(
                    "gpu-screen-recorder exited before recording started"
                    + (f": {detail[-500:]}" if detail else "")
                )
            if Path(path).exists():
                self._process = process
                self._path = path
                self._stderr = stderr
                return path
            time.sleep(0.05)
        process.send_signal(signal.SIGINT)
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        stderr.close()
        raise RuntimeError("gpu-screen-recorder did not create its output file")

    def _toggle_pause(self) -> bool:
        """Send the one signal that both pauses and resumes. False when
        there is no running recorder to send it to."""
        process = self._process
        if _GSR_PAUSE_SIGNAL is None or process is None or process.poll() is not None:
            return False
        try:
            process.send_signal(_GSR_PAUSE_SIGNAL)
        except OSError:
            return False
        return True

    def pause(self) -> bool:
        # The signal is a toggle, so the state is kept here: a second
        # pause() must not quietly resume.
        if self._paused:
            return True
        if not self._toggle_pause():
            return False
        self._paused = True
        return True

    def resume(self) -> None:
        if not self._paused:
            return
        if not self._toggle_pause():
            raise RuntimeError("gpu-screen-recorder is no longer running")
        self._paused = False

    def is_running(self) -> bool:
        process = self._process
        return process is None or process.poll() is None

    @staticmethod
    def _said(stderr) -> str:
        """The end of what the recorder printed, as ": ..." or nothing."""
        if stderr is None:
            return ""
        try:
            stderr.seek(0)
            detail = stderr.read().strip()
        except (OSError, ValueError):
            return ""
        return f": {detail[-500:]}" if detail else ""

    def stop(self) -> None:
        process, self._process = self._process, None
        path, self._path = self._path, None
        stderr, self._stderr = self._stderr, None
        self._paused = False
        if process is None:
            raise RuntimeError("gpu-screen-recorder: stop() called with no recording in progress")
        try:
            if process.poll() is not None:
                # It ended before anyone asked it to. An MP4 is only
                # playable once the recorder has closed it properly, so the
                # file there is not one: reporting it as saved handed the
                # user a video nothing opens.
                raise RuntimeError(
                    "gpu-screen-recorder stopped by itself before the recording "
                    "was finished, so the video is incomplete"
                    + self._said(stderr)
                )
            process.send_signal(signal.SIGINT)
            try:
                code = process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise RuntimeError(
                    "gpu-screen-recorder did not stop cleanly; the video may be incomplete"
                )
            # Both, because neither is enough: what it exits with after
            # SIGINT is not documented, and an unfinished file it was happy
            # with is not something to second-guess.
            if code != 0 and path is not None and not _mp4_is_finalised(path):
                raise RuntimeError(
                    f"gpu-screen-recorder failed ({code}) while finishing the video"
                    + self._said(stderr)
                )
            if path is None or not Path(path).is_file() or Path(path).stat().st_size == 0:
                raise RuntimeError(
                    "gpu-screen-recorder produced no playable output" + self._said(stderr)
                )
        finally:
            if stderr is not None:
                stderr.close()

    def discard(self) -> None:
        path = self._path
        try:
            self.stop()
        finally:
            if path is not None:
                Path(path).unlink(missing_ok=True)


# How long GNOME Shell is waited for. A Shell that has hung answers nothing,
# ever, and a D-Bus call without a limit waits with it -- the probe and
# pause() on the UI thread. Starting takes it ~500ms and stopping no more
# than the last frames take to write.
_PROBE_TIMEOUT_S = 2.0
_START_TIMEOUT_S = 15.0
_STOP_TIMEOUT_S = 15.0
_PAUSE_TIMEOUT_S = 5.0


class GnomeScreencastBackend(RecordingBackend):
    """`org.gnome.Shell.Screencast`, following `GnomeShellHelperBackend` in
    capture.py: manual D-Bus calls over jeepney, no wrapper library.
    Records a region straight to a file and works on GNOME under both X11
    and Wayland -- the primary route, since it's the only one that answers
    "how do you record on Wayland at all" (docs/design/recording.md).

    Three facts about Shell's own behaviour drive the shape of this class.
    All three were measured against a live GNOME Shell 46 session; every
    one of them contradicts what this file previously assumed, and each
    alone was enough to stop a recording from ever working:

    * **The recording dies with the D-Bus connection that started it.**
      Shell keys the in-progress screencast to the calling connection, so
      closing it once `ScreencastArea` returns leaves a truncated,
      duration-less file (measured: frozen at 4029 bytes, `duration=N/A`)
      and makes a later `StopScreencast()` from a fresh connection answer
      `False`. `_connection` is therefore opened by `start()` and held
      until `stop()`. Do not "tidy" this back into the open-call-close
      shape `GnomeShellHelperBackend.capture()` uses: that shape is right
      for a one-shot call and fatal for a stateful one.

    * **Shell chooses the container, and so the file extension.** It
      appends `.webm` to any path not already ending that way, so the file
      that appears is not the file that was asked for. `start()` returns
      the `filename_used` Shell reports instead of rejecting it.

    * **The interface moved.** GNOME 41 split Screencast out of the main
      shell object into a service of its own; Shell 46 answers only at the
      new address and returns "No such interface" at the old one.

    Shell has no pause and no audio, so both are built beside it on the
    system ffmpeg (`snipux.ffmpeg`), and neither exists without one. A
    paused recording is **pieces**: pause stops Shell's screencast, resume
    starts another with the same area, and stop joins them into the file
    the first one wrote. Sound is recorded beside each piece and joined to
    it the same way. A recording never paused and silent is one file,
    untouched by ffmpeg, exactly as before.
    """

    # (bus name, object path), current layout first, legacy second -- see
    # the class docstring. Tried in order rather than either being assumed,
    # the same collect-and-report habit CLAUDE.md asks of capture backends.
    _ADDRESSES = (
        ("org.gnome.Shell.Screencast", "/org/gnome/Shell/Screencast"),
        ("org.gnome.Shell", "/org/gnome/Shell"),
    )
    _INTERFACE = "org.gnome.Shell.Screencast"
    _PROPERTIES_INTERFACE = "org.freedesktop.DBus.Properties"

    def __init__(self, *, popen=subprocess.Popen, run=subprocess.run, clock=time.time):
        # The live recording's lifeline, held from start() to stop() -- see
        # the class docstring for why closing it early truncates the file.
        self._connection = None
        # Which of `_ADDRESSES` answered, remembered by the availability
        # probe so start()/stop() address the same object without probing
        # again -- and so both halves of one recording are guaranteed to
        # talk to the same one.
        self._address = None
        # What each resume re-asks Shell for, and the pieces so far.
        self._rect: QRectF | None = None
        self._requested_path: str | None = None
        self._pieces: list[_Piece] = []
        # Set once Shell has said the recording is over without being asked.
        self._ended = False
        # What `take_warning` has to say, and whether it has said it: one
        # dead sound capture is one sentence however many pieces follow.
        self._warning: str | None = None
        self._warned_of_sound = False
        # Where ffmpeg is run from, swapped by the tests: none may run a
        # real one.
        self._popen = popen
        self._run = run
        self._clock = clock

    @property
    def can_pause(self) -> bool:
        return ffmpeg.probe() is not None

    def pause_unavailable_reason(self) -> str | None:
        if self.can_pause:
            return None
        return (
            "Pausing a recording on Linux needs ffmpeg installed, to join "
            "the pieces when it stops."
        )

    # Nothing here is a QObject: jeepney's connection is a plain socket,
    # opened by start() and used by stop() strictly one thread at a time,
    # ordered by the completion signal. This is the backend the off-thread
    # start was measured for.
    starts_off_thread = True
    # stop() joins a paused recording's pieces and muxes its sound with
    # ffmpeg, each run allowed up to two minutes. The same socket-and-
    # subprocess reasoning holds: nothing in it belongs to a thread.
    stops_off_thread = True

    def name(self) -> str:
        return "gnome-screencast"

    def is_available(self) -> bool:
        return self._screencast_supported() is True

    def unavailable_reason(self) -> str | None:
        result = self._screencast_supported()
        return None if result is True else result

    @staticmethod
    def _reply_error(reply) -> str | None:
        """The D-Bus error text carried by `reply`, or None if `reply` is
        not an error.

        jeepney's blocking API *returns* an error message rather than
        raising it, and an error body is a bare `(message,)` -- the same
        arity a `Properties.Get` reply has. Unpacking one as the other is
        how "No such interface" surfaced as `ValueError: too many values
        to unpack (expected 2)`, discarding the one sentence that said
        what was actually wrong.
        """
        if getattr(reply.header, "message_type", None) is not _jeepney().MessageType.error:
            return None
        body = getattr(reply, "body", None) or ()
        return str(body[0]) if body else "unspecified D-Bus error"

    def _address_or_default(self) -> tuple[str, str]:
        """The address the availability probe settled on, or the current
        layout if nothing has probed yet.

        `start()` deliberately does not probe on its own: a probe costs a
        `Properties.Get` round trip, and `RecorderRegistry.start()` has
        always called `available()` (and so `is_available()`) immediately
        beforehand, which is what fills `_address` in.
        """
        return self._address or self._ADDRESSES[0]

    def _screencast_supported(self) -> bool | str:
        """True if `ScreencastSupported` is set at one of `_ADDRESSES`,
        otherwise a reason string naming what each address answered.

        Unlike `GnomeShellHelperBackend.is_available()`'s cheap
        `XDG_SESSION_TYPE` guess, this makes real `Properties.Get` round
        trips -- a Wayland-but-not-GNOME session would sail past a
        session-type gate and only fail once `start()` was already
        attempted, and the acceptance criterion is specifically about
        `org.gnome.Shell.Screencast`'s own availability, not the session
        type. `RecorderRegistry.start()` calls this once per attempt, not
        in a hot loop, so the round trip is worth paying for a real answer
        instead of a guess -- do not "fix" this back to an env-var check.

        Folds "why not" into the return value rather than a bare bool
        because a failure has several distinct shapes (connection refused,
        no such interface, no such property, a malformed reply) worth
        naming individually rather than collapsing into one message.
        """
        try:
            connection = open_dbus_connection(bus="SESSION")
        except Exception as exc:  # noqa: BLE001 - reported, not swallowed
            return f"{type(exc).__name__}: {exc}"
        reasons = []
        try:
            for bus_name, object_path in self._ADDRESSES:
                outcome = self._query_supported(connection, bus_name, object_path)
                if outcome is True:
                    self._address = (bus_name, object_path)
                    return True
                reasons.append(f"{object_path}: {outcome}")
        finally:
            connection.close()
        return "; ".join(reasons)

    def _query_supported(self, connection, bus_name: str, object_path: str) -> bool | str:
        """Ask one address whether screencasting is supported."""
        try:
            properties = _jeepney().DBusAddress(
                object_path,
                bus_name=bus_name,
                interface=self._PROPERTIES_INTERFACE,
            )
            message = _jeepney().new_method_call(
                properties, "Get", "ss", (self._INTERFACE, "ScreencastSupported")
            )
            reply = connection.send_and_get_reply(message, timeout=_PROBE_TIMEOUT_S)
            error = self._reply_error(reply)
            if error is not None:
                return error
            # A Properties.Get reply's body is a single variant, which
            # jeepney's low-level API represents as a (signature, value)
            # pair -- not a bare bool -- so this must unwrap one level
            # further than a plain method reply would.
            (variant,) = reply.body
            _signature, supported = variant
        except Exception as exc:  # noqa: BLE001 - reported, not swallowed
            return f"{type(exc).__name__}: {exc}"
        if not supported:
            return "org.gnome.Shell.Screencast reports ScreencastSupported=False"
        return True

    def start(self, rect: QRectF | None, path: str) -> str:
        """Begin recording to `path` -- `rect` via `ScreencastArea`, or the
        whole virtual desktop via bare `Screencast` when `rect` is None --
        and return the path Shell reports it is actually writing.

        `path` is a request, not a guarantee: Shell picks the container and
        renames accordingly (see the class docstring), so the return value
        is the only path that will exist when `stop()` returns. It must be
        absolute; older Shell versions resolve a relative filename against
        their own videos directory rather than the caller's working
        directory, and every downstream consumer (stat, move, clipboard
        reference) needs a path it can find.

        The connection opened here stays open -- it is what keeps the
        recording alive -- and is closed by `stop()`, or immediately if
        starting fails, so a failed start leaks neither a socket nor a
        half-started server-side recording.

        `rect` is None specifically for "the whole screen", not a
        monitor-sized region: a monitor-sized rect isn't reliably
        distinguishable from a large region, especially on a multi-monitor
        desktop where "whole screen" is one display, not the union of all
        of them, so callers that mean the whole virtual desktop must say so
        by omitting `rect` rather than by passing its dimensions.
        """
        self._rect = rect
        self._requested_path = path
        self._pieces = []
        self._warning = None
        self._warned_of_sound = False
        return self._start_piece(path)

    def _start_piece(self, path: str) -> str:
        """Start Shell recording the area to `path`, and its sound beside
        it; return the file Shell is writing.

        The sound starts first. Shell's call blocks for ~400ms while it
        builds its pipeline, and sound that began inside that wait is
        trimmed off at the join, where sound that began after the video
        would leave a silent gap at the front.
        """
        audio = self._start_audio(path)
        bus_name, object_path = self._address_or_default()
        try:
            connection = open_dbus_connection(bus="SESSION")
        except Exception:
            self._drop_audio(audio)
            raise
        try:
            self._watch_for_the_end(connection, bus_name)
            shell = _jeepney().DBusAddress(
                object_path, bus_name=bus_name, interface=self._INTERFACE
            )
            if self._rect is None:
                reply = self._call_screencast(connection, shell, path)
            else:
                reply = self._call_screencast_area(connection, shell, self._rect, path)
            actual_path = self._finish_start(reply, path)
        except Exception:
            # A call that timed out included: whatever it was going to
            # start, Shell ends when the connection that asked goes.
            connection.close()
            self._drop_audio(audio)
            raise
        self._ended = False
        self._connection = connection
        self._pieces.append(_Piece(actual_path, self._clock(), audio))
        return actual_path

    @staticmethod
    def _drop_audio(audio: _PulseAudioCapture | None) -> None:
        if audio is not None:
            audio.stop()
            Path(audio.path).unlink(missing_ok=True)

    def _watch_for_the_end(self, connection, bus_name: str) -> None:
        """Ask the bus to tell this connection if the recording ends by
        itself: Shell's `Error` signal, or Shell's recorder going away.

        Sent without waiting for an answer. A Shell too old to have the
        signal, or a bus that refuses, only leaves things as they were.
        """
        rules = (
            f"type='signal',interface='{self._INTERFACE}',member='Error'",
            "type='signal',sender='org.freedesktop.DBus',"
            f"member='NameOwnerChanged',arg0='{bus_name}'",
        )
        for rule in rules:
            connection.send(_jeepney().message_bus.AddMatch(rule))

    def is_running(self) -> bool:
        """Reads what the bus has already delivered, and never waits."""
        connection = self._connection
        if connection is None:
            # Not started, or paused between pieces.
            return True
        try:
            # Bounded: anything else on the connection is a handful of
            # replies nobody is waiting for.
            for _ in range(20):
                if self._ended:
                    break
                self._ended = self._says_it_ended(connection.receive(timeout=0))
        except TimeoutError:
            pass
        except (OSError, EOFError, ConnectionError):
            # The bus itself went, and the recording with it.
            self._ended = True
        return not self._ended

    def _says_it_ended(self, message) -> bool:
        jeepney = _jeepney()
        if message.header.message_type is not jeepney.MessageType.signal:
            return False
        member = message.header.fields.get(jeepney.HeaderFields.member)
        if member == "Error":
            return True
        if member != "NameOwnerChanged":
            return False
        name, old, new = message.body
        # An owner appearing is the recorder being started by our own call.
        return name == self._address_or_default()[0] and bool(old) and old != new

    def take_warning(self) -> str | None:
        piece = self._pieces[-1] if self._pieces else None
        if piece is not None and piece.audio is not None and piece.audio.ended_early:
            self._warn_of_sound(
                "The sound stopped being recorded. The video is still being recorded."
            )
        warning, self._warning = self._warning, None
        return warning

    def _warn_of_sound(self, warning: str) -> None:
        if not self._warned_of_sound:
            self._warned_of_sound = True
            self._warning = warning

    def _start_audio(self, path: str) -> _PulseAudioCapture | None:
        if self.audio_source not in _PulseAudioCapture.DEVICES:
            return None
        capabilities = ffmpeg.probe()
        if capabilities is None or not capabilities.records_sound:
            # The bar greys a source this cannot record, and the controller
            # falls back to none (`Platform.audio_source_unavailable_reason`),
            # so this is ffmpeg gone mid-session: a silent recording beats
            # none at all.
            self._warn_of_sound("The sound cannot be recorded: ffmpeg is missing.")
            return None
        audio = _PulseAudioCapture(
            capabilities.binary,
            self.audio_source,
            f"{path}.audio{len(self._pieces) + 1}.mka",
            popen=self._popen,
            clock=self._clock,
        )
        try:
            audio.start()
        except OSError as exc:
            self._warn_of_sound(f"The sound cannot be recorded: {exc}.")
            return None
        return audio

    def _screencast_options(self) -> dict:
        """The `a{sv}` options dict shared by `ScreencastArea` and
        `Screencast`, from this recording's `options` -- which the caller
        sets at each start, so a Settings change takes effect on the next
        recording, and which every piece of a paused one then shares.

        jeepney's low-level API wants each `a{sv}` entry as its own
        `(dbus-signature, value)` pair, not a bare value. `draw-cursor` is
        Shell's boolean option for whether the cursor is composited into
        the recording, `framerate` its integer frames-per-second request.
        Both spellings are confirmed accepted by a live GNOME Shell 46
        session, which recorded real-time video with them (5.05s of wall
        clock producing a 5028ms file).
        """
        return {
            "draw-cursor": ("b", self.options.draw_cursor),
            "framerate": ("i", self.options.frame_rate),
        }

    def _call_screencast_area(self, connection, shell, rect: QRectF, path: str):
        """Issue `ScreencastArea(iiiisa{sv})` for `rect` and return the reply."""
        # Round left/top/right/bottom independently and take the
        # difference for width/height, not independently-rounded
        # width/height, so adjacent regions stay pixel-aligned -- same
        # reasoning as Frame.crop() in capture.py.
        left = round(rect.left())
        top = round(rect.top())
        right = round(rect.left() + rect.width())
        bottom = round(rect.top() + rect.height())

        message = _jeepney().new_method_call(
            shell,
            "ScreencastArea",
            "iiiisa{sv}",
            (
                left,
                top,
                right - left,
                bottom - top,
                path,
                self._screencast_options(),
            ),
        )
        return connection.send_and_get_reply(message, timeout=_START_TIMEOUT_S)

    def _call_screencast(self, connection, shell, path: str):
        """Issue whole-desktop `Screencast(sa{sv})` and return the reply."""
        message = _jeepney().new_method_call(
            shell,
            "Screencast",
            "sa{sv}",
            (
                path,
                self._screencast_options(),
            ),
        )
        return connection.send_and_get_reply(message, timeout=_START_TIMEOUT_S)

    @staticmethod
    def _finish_start(reply, path: str) -> str:
        """Shared success/filename handling for both `start()` calls;
        returns the filename Shell says it is writing.

        That filename is authoritative and routinely *not* `path` -- Shell
        appends `.webm` to anything not already named that way. This check
        used to reject any mismatch, which meant every real GNOME
        recording failed here *after* Shell had already started one,
        orphaning both the server-side recording and the file. A
        non-absolute answer is still refused, for the reason `start()`
        gives -- asked of `posixpath`, not `os.path`, because the answer
        comes from GNOME Shell and is always a POSIX path whatever
        interpreter reads it. `os.path.isabs()` is `ntpath.isabs()` on a
        Windows dev box, which since Python 3.13 calls a drive-less
        `/tmp/out.webm` *not* absolute -- enough to fail this backend's
        tests there while they pass on the Linux box that actually runs it.
        """
        error = GnomeScreencastBackend._reply_error(reply)
        if error is not None:
            raise RuntimeError(f"gnome-screencast: {error}")
        success, filename = reply.body
        if not success:
            raise RuntimeError("gnome-screencast: recording start reported failure")
        if not filename or not posixpath.isabs(str(filename)):
            raise RuntimeError(
                f"gnome-screencast: reported a non-absolute recording path "
                f"{filename!r} for the requested {path!r}"
            )
        return str(filename)

    def stop(self) -> None:
        """End the recording, and join its pieces and sound into the file
        the first piece wrote.

        A recording never paused and silent is left exactly as Shell wrote
        it; ffmpeg is never run for one.
        """
        if self._connection is None and not self._pieces:
            raise RuntimeError(
                "gnome-screencast: stop() called with no recording in progress"
            )
        try:
            if self._connection is not None:
                self._stop_piece()
        except Exception as exc:
            # Whatever Shell made of it, there are files: hand them over
            # rather than leave them where only a sweep would find them.
            pieces, self._pieces = self._pieces, []
            raise self._parts_error(str(exc), pieces) from exc
        pieces, self._pieces = self._pieces, []
        if len(pieces) == 1 and pieces[0].audio is None:
            return
        self._assemble(pieces)

    @staticmethod
    def _parts_error(message: str, pieces: list[_Piece]) -> RecordingPartsError:
        return RecordingPartsError(
            message,
            [piece.video for piece in pieces],
            [piece.audio.path for piece in pieces if piece.audio is not None],
        )

    def pause(self) -> bool:
        """End the current piece. Shell has no pause call; the next piece
        starts on `resume()`, and `stop()` joins them."""
        if self._connection is None or not self.can_pause:
            return False
        # On the UI thread, unlike stop(), so it is not given as long.
        self._stop_piece(_PAUSE_TIMEOUT_S)
        return True

    def resume(self) -> None:
        """Start the next piece: the same area, frame rate and cursor, to a
        name of its own beside the first. Blocks for Shell's ~400ms start,
        as `start()` does."""
        if self._connection is not None:
            return
        self._start_piece(f"{self._requested_path}.part{len(self._pieces) + 1}")

    def discard(self) -> None:
        """Stop, and delete every piece and its sound -- nothing is joined."""
        try:
            if self._connection is not None:
                self._stop_piece()
        finally:
            pieces, self._pieces = self._pieces, []
            for piece in pieces:
                Path(piece.video).unlink(missing_ok=True)
                if piece.audio is not None:
                    Path(piece.audio.path).unlink(missing_ok=True)

    def _stop_piece(self, timeout: float | None = None) -> None:
        """End the piece in progress via `StopScreencast()`, on the very
        connection `_start_piece()` opened, then its sound.

        Reusing that connection is load-bearing, not tidiness: Shell keys
        the in-progress recording to the calling connection, and a
        `StopScreencast()` from any other one answers `False` while leaving
        the real recording running (measured on Shell 46). The connection
        is closed here whatever happens, since the recording is over either
        way and a held-open socket would otherwise outlive it. The sound
        stops after the video, so it covers all of it; the join trims the
        end.
        """
        connection = self._connection
        bus_name, object_path = self._address_or_default()
        try:
            shell = _jeepney().DBusAddress(
                object_path, bus_name=bus_name, interface=self._INTERFACE
            )
            reply = connection.send_and_get_reply(
                _jeepney().new_method_call(shell, "StopScreencast"),
                timeout=timeout or _STOP_TIMEOUT_S,
            )
        except TimeoutError as exc:
            raise RuntimeError(
                "gnome-screencast: GNOME Shell did not answer StopScreencast()"
            ) from exc
        finally:
            connection.close()
            self._connection = None
            if self._pieces and self._pieces[-1].audio is not None:
                self._pieces[-1].audio.stop()

        error = self._reply_error(reply)
        if error is not None:
            raise RuntimeError(f"gnome-screencast: StopScreencast() failed: {error}")
        (success,) = reply.body
        if not success:
            raise RuntimeError("gnome-screencast: StopScreencast() reported failure")

    def _assemble(self, pieces: list[_Piece]) -> None:
        """Put each piece's sound on it, join the pieces in order, and put
        the result where the first piece was.

        Every step copies streams rather than re-encoding, so this takes a
        moment even for a long recording. The pieces go only once the joined
        file is checked -- ffmpeg exited cleanly and it is no more than half a
        second shorter than they are -- and if anything fails they are all
        kept and handed back in `RecordingPartsError`.
        """
        final = pieces[0].video
        made: list[str] = []
        try:
            capabilities = ffmpeg.probe()
            if capabilities is None:
                raise RuntimeError("ffmpeg is no longer installed")
            binary = capabilities.binary
            expected = 0.0
            parts = []
            sounding = [piece for piece in pieces if self._has_sound(piece)]
            for piece in pieces:
                length = self._duration(binary, piece.video)
                if length is None:
                    raise RuntimeError(f"could not read the length of {piece.video}")
                expected += length
                if not sounding:
                    parts.append(piece.video)
                    continue
                muxed = f"{piece.video}.av.webm"
                made.append(muxed)
                if piece in sounding:
                    arguments = self._mux_arguments(
                        piece, piece.audio.started_at(), length, muxed
                    )
                else:
                    arguments = self._silence_arguments(piece, length, muxed)
                self._ffmpeg(binary, arguments)
                parts.append(muxed)
            if any(piece.audio is not None for piece in pieces) and len(sounding) < len(pieces):
                self._warn_of_sound(
                    "The sound could not be recorded, so the recording is silent."
                    if not sounding else
                    "The sound of part of this recording could not be recorded."
                )
            if len(parts) == 1:
                joined = parts[0]
            else:
                listing = f"{final}.pieces.txt"
                joined = f"{final}.joined.webm"
                made += [listing, joined]
                Path(listing).write_text(
                    "".join(f"file '{_concat_quoted(part)}'\n" for part in parts)
                )
                self._ffmpeg(
                    binary,
                    ["-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", joined],
                )
            # Only "not shorter": a piece lost or cut short is what the check
            # is for, since the pieces go next. Longer is harmless and
            # routine. Shell sends a frame only when the screen changes, so
            # a still one runs at a frame or two a second, and the length a
            # file reports counts its last frame as lasting that long --
            # measured: two 2.01s pieces of a static screen joined to a file
            # reporting 5.06s, with 4.05s of sound and video in it.
            length = self._duration(binary, joined)
            if length is None or length < expected - 0.5:
                raise RuntimeError(
                    f"the joined recording is {length}s long, not the {expected:.2f}s "
                    "its pieces add up to"
                )
            os.replace(joined, final)
        except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
            for path in made:
                Path(path).unlink(missing_ok=True)
            raise self._parts_error(
                f"gnome-screencast: could not join the recording's pieces: {exc}", pieces
            ) from exc
        for path in made:
            if path != joined:
                Path(path).unlink(missing_ok=True)
        for piece in pieces:
            if piece.video != final:
                Path(piece.video).unlink(missing_ok=True)
            # Sound that could not be lined up is not in the result, so it is
            # left for the next launch to recover.
            if piece.audio is not None and (
                piece in sounding or not self._written(piece.audio.path)
            ):
                Path(piece.audio.path).unlink(missing_ok=True)

    @staticmethod
    def _written(path: str) -> bool:
        try:
            return Path(path).stat().st_size > 0
        except OSError:
            return False

    def _has_sound(self, piece: _Piece) -> bool:
        return (
            piece.audio is not None
            and piece.audio.started_at() is not None
            and self._written(piece.audio.path)
        )

    @staticmethod
    def _silence_arguments(piece: _Piece, length: float, output: str) -> list[str]:
        """The video as it is, with silence for its sound. The join copies
        streams, and takes which ones there are from the first piece: one
        piece without a track among others that have one lost the sound of
        all of them, or the join."""
        return [
            "-i", piece.video, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
            "-c:a", "libopus", "-b:a", "128k", "-t", f"{length:.3f}", output,
        ]

    @staticmethod
    def _mux_arguments(
        piece: _Piece, audio_start: float, length: float, output: str
    ) -> list[str]:
        """The video as it is, with its sound lined up: trimmed by however
        long it ran before the video started, or delayed by however long it
        started after, and cut at the video's own `length` -- the sound
        stops after the video does.
        """
        lead = piece.started_at - audio_start
        audio_input = (
            ["-ss", f"{lead:.3f}"] if lead >= 0 else ["-itsoffset", f"{-lead:.3f}"]
        )
        return [
            "-i", piece.video, *audio_input, "-i", piece.audio.path,
            "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-t", f"{length:.3f}", output,
        ]

    def _ffmpeg(self, binary: str, arguments: list[str]) -> None:
        result = self._run(
            [binary, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *arguments],
            capture_output=True, text=True, timeout=120,
        )
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg failed: {result.stderr.strip()[-300:]}")

    def _duration(self, binary: str, path: str) -> float | None:
        """A file's length in seconds, from `ffmpeg -i`'s report, or None."""
        result = self._run(
            [binary, "-hide_banner", "-nostdin", "-i", path],
            capture_output=True, text=True, timeout=30,
        )
        match = _DURATION.search(result.stderr or "")
        if match is None:
            return None
        hours, minutes, seconds = match.groups()
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _concat_quoted(path: str) -> str:
    """`path` for a line of ffmpeg's concat list, which quotes with single
    quotes and escapes one as `'\''`."""
    return path.replace("'", "'\\''")


def build_linux_registry() -> RecorderRegistry:
    """Linux recorders in preference order: Wayland tool, then GNOME."""
    registry = RecorderRegistry()
    registry.add(GpuScreenRecorderBackend())
    registry.add(GnomeScreencastBackend())
    return registry


def _rect_to_screen_pixels(rect: QRectF, screen_geometry: QRectF, ratio: float) -> QRect:
    """Map `rect` (absolute logical virtual-desktop coordinates, per
    `RecordingBackend.start()`) into the pixel space of the `QVideoFrame`
    `QScreenCapture` delivers for the screen with logical geometry
    `screen_geometry` and device-pixel ratio `ratio`.

    A pure function of its arguments -- no `QScreen` touched -- so the
    crop-rect arithmetic is unit-testable without a display, the same
    reason `Frame.crop()` in capture.py stays a plain calculation. Same
    left/top/right/bottom-independently-rounded, width/height-as-difference
    pattern as `Frame.crop()` and `GnomeScreencastBackend
    ._call_screencast_area()`: an independently-rounded width/height can
    drift a pixel off the position-derived edges under fractional scaling.
    """
    local_left = rect.left() - screen_geometry.left()
    local_top = rect.top() - screen_geometry.top()

    left = round(local_left * ratio)
    top = round(local_top * ratio)
    right = round((local_left + rect.width()) * ratio)
    bottom = round((local_top + rect.height()) * ratio)

    return QRect(left, top, right - left, bottom - top)


def _screen_for_rect(rect: QRectF):
    """The `QScreen` `rect` actually lies on, for a rect in absolute logical
    virtual-desktop coordinates (the space `RecordingBackend.start()` is
    documented to take).

    `QScreenCapture` captures one whole `QScreen`, so *which* screen it is
    pointed at decides both the pixels recorded and the geometry/DPR the
    crop rect must be mapped through. Those two must agree: reading the
    primary screen's geometry while capturing a different one produces a
    crop taken at the right offsets out of the wrong monitor.

    Falls back to the primary screen when `screenAt()` answers None, which
    it does for a centre landing in the dead space between two staggered
    monitors. That fallback restores the old primary-only behaviour rather
    than crashing -- wrong pixels beat no recording, and the caller has
    already committed to recording something by this point.
    """
    screen = QGuiApplication.screenAt(rect.center().toPoint())
    return screen if screen is not None else QGuiApplication.primaryScreen()


def _bytes_per_pixel(pixel_format: "QVideoFrameFormat.PixelFormat") -> int:
    """Bytes per pixel for a `QVideoFrame` pixel format, via the `QImage`
    format Qt itself considers equivalent -- there is no direct
    bytes-per-pixel accessor on `QVideoFrameFormat`. Used to size the
    row-wise crop copy in `_crop_frame()`.
    """
    image_format = QVideoFrameFormat.imageFormatFromPixelFormat(pixel_format)
    depth = QImage(1, 1, image_format).depth()
    if depth <= 0 or depth % 8 != 0:
        raise RuntimeError(
            f"qt-native: pixel format {pixel_format!r} isn't a whole number of "
            "bytes per pixel, can't crop it row-wise"
        )
    return depth // 8


def _clamp_rect_to_frame(pixel_rect: QRect, frame_width: int, frame_height: int) -> QRect:
    """Clamp `pixel_rect` to `frame`'s actual pixel bounds.

    `_rect_to_screen_pixels()`'s screen-geometry-times-device-pixel-ratio
    arithmetic is an estimate of the frame `QScreenCapture` will actually
    deliver, not a guarantee of it -- a region dragged flush against a
    screen edge, combined with device-pixel-ratio rounding (CLAUDE.md:
    "coordinates are the sharp edge here"), can round the estimate one
    pixel past the frame's real buffer. `frame.width()`/`frame.height()`
    are the one place that actually knows the true bounds, so clamping
    against them here, right before `_crop_frame()` slices `src_bits` at
    the computed offsets, is what stops a one-pixel-over rect from reading
    (or writing) past the end of a row.
    """
    left = max(0, min(pixel_rect.left(), frame_width))
    top = max(0, min(pixel_rect.top(), frame_height))
    right = max(left, min(pixel_rect.left() + pixel_rect.width(), frame_width))
    bottom = max(top, min(pixel_rect.top() + pixel_rect.height(), frame_height))
    return QRect(left, top, right - left, bottom - top)


def _crop_frame(frame: QVideoFrame, pixel_rect: QRect) -> QVideoFrame:
    """Return a new `QVideoFrame` covering `pixel_rect` of `frame`, copied
    row-wise in `frame`'s own native pixel format.

    The spike measured this at 1.52ms/frame, versus 5.47ms going through
    `toImage()`/`convertToFormat()` -- the difference between sustaining
    30fps and not, so this must never round-trip through `QImage`.
    `frame` is unmapped in a `finally`, mirroring CLAUDE.md's "never leave
    a QPainter open across a read of the pixmap it is painting" -- an
    unmapped-too-late or never-unmapped `QVideoFrame` is the same class of
    bug.

    `pixel_rect` is clamped to `frame`'s own `width()`/`height()` before
    any byte-slicing happens -- see `_clamp_rect_to_frame()`.
    """
    pixel_rect = _clamp_rect_to_frame(pixel_rect, frame.width(), frame.height())
    source_format = frame.surfaceFormat()
    pixel_format = source_format.pixelFormat()
    bytes_per_pixel = _bytes_per_pixel(pixel_format)
    row_bytes = pixel_rect.width() * bytes_per_pixel

    # The size/pixel-format constructor copies neither the stream frame rate
    # nor the colour metadata, and the frame rate is load-bearing: the
    # encoder builds its output type from the *first* frame pushed, and
    # Media Foundation's H264 encoder refuses a type whose frame rate is 0
    # ("could not set output type (80004005)" -> "Could not initialize
    # encoder"). The recording then lands as a 0-byte file while start()
    # has already returned successfully. Carrying the source's own rate
    # here means the very first frame already describes itself correctly;
    # nothing said to the recorder after record() reaches the encoder (see
    # `_start_region`). The colour fields are copied for the same
    # "describe the frame honestly" reason; QScreenCapture reports them
    # Undefined/Unknown today, so they cost nothing and stop this from
    # silently mattering if it ever reports otherwise.
    out_format = QVideoFrameFormat(pixel_rect.size(), pixel_format)
    out_format.setStreamFrameRate(source_format.streamFrameRate())
    out_format.setColorSpace(source_format.colorSpace())
    out_format.setColorRange(source_format.colorRange())
    out_format.setColorTransfer(source_format.colorTransfer())

    out_frame = QVideoFrame(out_format)
    # startTime()/endTime() are metadata accessors, not buffer accessors --
    # copying them here has no interaction with the map/unmap ordering
    # below. This is the fix for SNX-125: a freshly constructed QVideoFrame
    # defaults both to -1 (untimed), and nothing else in this module ever
    # carried `frame`'s real capture timestamps onto the cropped copy, so
    # QMediaRecorder laid whatever it received down at its own nominal
    # spacing instead of the rate frames actually arrived at.
    out_frame.setStartTime(frame.startTime())
    out_frame.setEndTime(frame.endTime())
    if not out_frame.map(QVideoFrame.MapMode.WriteOnly):
        raise RuntimeError("qt-native: could not map cropped video frame for writing")

    if not frame.map(QVideoFrame.MapMode.ReadOnly):
        out_frame.unmap()
        raise RuntimeError("qt-native: could not map source video frame for reading")
    try:
        src_stride = frame.bytesPerLine(0)
        dst_stride = out_frame.bytesPerLine(0)
        src_bits = frame.bits(0)
        src_bits.setsize(src_stride * frame.height())
        dst_bits = out_frame.bits(0)
        dst_bits.setsize(dst_stride * pixel_rect.height())

        left_offset = pixel_rect.left() * bytes_per_pixel
        for row in range(pixel_rect.height()):
            src_start = (pixel_rect.top() + row) * src_stride + left_offset
            dst_start = row * dst_stride
            dst_bits[dst_start : dst_start + row_bytes] = bytes(
                src_bits[src_start : src_start + row_bytes]
            )
    finally:
        frame.unmap()
        out_frame.unmap()
    return out_frame


class _RegionCropWorker(QObject):
    """Crops and forwards frames off the frame-delivery thread.

    Lives on its own `QThread` (see `WindowsRecorderBackend._start_region`)
    -- the spike measured cropping and sending inline in the
    `QVideoSink.videoFrameChanged` handler halving throughput, 29fps to
    17fps. `on_frame` and `on_ready_to_send` are connected to
    `videoFrameChanged`/`readyToSendVideoFrame` with an explicit
    `Qt.ConnectionType.QueuedConnection`, so both run on this worker's
    thread regardless of which thread emits the signal.

    Holds at most one pending frame: an arriving frame *replaces* whatever
    is already pending rather than queuing behind it, since the goal is a
    smooth 30fps *output*, not encoding every captured frame at whatever
    rate the encoder can chew through. `sendVideoFrame()` is only ever
    called once `readyToSendVideoFrame` has actually fired -- never
    speculatively -- which is what respects `QVideoFrameInput`'s
    backpressure: the spike's own failure mode, calling `sendVideoFrame()`
    while the encoder was still busy, dropped 47 of 48 frames.

    Tracks readiness explicitly (`_ready`) rather than sending only from
    inside `on_ready_to_send`, confirmed necessary by hand:
    `readyToSendVideoFrame` is edge-triggered and, in practice, fires once
    immediately on construction -- *before* the first frame has arrived.
    A version that only ever sent from `on_ready_to_send` (checking for a
    pending frame and giving up if there wasn't one yet) missed that first
    edge, found no frame waiting, and then waited forever: nothing calls
    `sendVideoFrame()`, so no further `readyToSendVideoFrame` ever fires,
    and zero frames ever reach the recorder -- a real, reproduced stall,
    not a hypothetical one. Recording readiness and consuming it from
    *both* `on_frame` and `on_ready_to_send` (whichever of the two events
    happens second triggers the send) fixes that regardless of which
    order they arrive in, while still never sending unless `_ready` says
    the encoder actually asked for a frame.

    Coalescing to at most one pending frame stays correct now that
    `_crop_frame()` carries real timing (SNX-125): a frame dropped here
    simply leaves a bigger, honest gap between its surviving neighbours'
    `startTime()`s, rather than the silently-wrong nominal spacing the
    encoder used to fabricate for whatever it received. Don't mistake this
    coalescing itself for that bug -- the bug was the missing timing on the
    frames that *did* survive, not the dropping.

    `pause()`/`resume()` (#87) are how the region path answers
    `RecordingBackend.can_pause`: `QScreenCapture` never stops delivering
    frames, so pausing here means simply not forwarding them, and resuming
    means shifting every later frame's timestamp back by however long that
    gap lasted -- `on_frame` is what actually applies the running total,
    `_pause_offset_us`, so a pause never shows up as a frozen still, only
    as absent time. Both touch nothing but this object's own Python
    attributes, never a Qt Multimedia call (`sendVideoFrame`, the one call
    on this object that genuinely needs to run on `_worker_thread`, is
    never reached from either) -- so calling them directly from
    `WindowsRecorderBackend.pause()`/`resume()` on the UI thread, while
    `on_frame` runs on the worker thread, is safe under the GIL the same
    way `stop()`'s direct `disconnect()` call already is; the only thing a
    genuinely unlucky interleaving could do is place the pause boundary one
    frame early or late.
    """

    def __init__(self, frame_input: QVideoFrameInput, pixel_rect: QRect):
        super().__init__()
        self._frame_input = frame_input
        self._pixel_rect = pixel_rect
        self._pending: QVideoFrame | None = None
        self._ready = False
        self._paused = False
        # The most recent frame's own startTime() -- the clock pause()/
        # resume() measure the paused span in, since it is the one clock
        # `_crop_frame()`'s output timestamps are already expressed in.
        # -1 means "no frame has arrived yet".
        self._last_frame_time = -1
        self._pause_started_at = -1
        self._pause_offset_us = 0

    def on_frame(self, frame: QVideoFrame) -> None:
        if frame.startTime() >= 0:
            self._last_frame_time = frame.startTime()
        if self._paused:
            return
        if self._pause_offset_us:
            frame.setStartTime(frame.startTime() - self._pause_offset_us)
            end_time = frame.endTime()
            if end_time >= 0:
                frame.setEndTime(end_time - self._pause_offset_us)
        self._pending = frame
        if self._ready:
            self._send_pending()

    def pause(self) -> None:
        """Stop forwarding frames to the encoder. Any frame already
        pending is dropped rather than carried across the gap -- letting
        it survive to be sent after `resume()` would apply this pause's
        offset to a timestamp captured before the pause even began.
        """
        self._paused = True
        self._pending = None
        self._pause_started_at = self._last_frame_time

    def resume(self) -> None:
        """The counterpart to `pause()`: fold how long that span lasted
        into `_pause_offset_us`, which `on_frame` subtracts from every
        later frame's timestamp.
        """
        if self._pause_started_at >= 0 and self._last_frame_time >= 0:
            self._pause_offset_us += max(
                0, self._last_frame_time - self._pause_started_at
            )
        self._pause_started_at = -1
        self._paused = False

    def on_ready_to_send(self) -> None:
        self._ready = True
        if self._pending is not None:
            self._send_pending()

    def _send_pending(self) -> None:
        frame, self._pending = self._pending, None
        self._ready = False
        self._frame_input.sendVideoFrame(_crop_frame(frame, self._pixel_rect))


class WindowsRecorderBackend(RecordingBackend):
    """Qt's `QScreenCapture` + `QMediaRecorder`, per the SNX-118 spike
    (measured on Windows 11, PyQt6 6.11) and `docs/design/recording.md`'s
    ticket 3.

    Two genuinely different paths, branching in `start()` on whether `rect`
    is given, not one pipeline with cropping made a no-op -- the acceptance
    criterion that full screen must not pay for interception has to be true
    structurally, not by a fast no-op branch inside a shared path:

    * **Full screen** (`rect is None`): one `QMediaCaptureSession` wiring
      `QScreenCapture` straight to `QMediaRecorder`. No `QVideoSink`, no
      `QVideoFrameInput`, no worker thread -- none of that machinery is
      even constructed.
    * **Region**: the spike's two-session design. `QScreenCapture` ->
      `QVideoSink` on one session (interception only, never touches the
      recorder); `QVideoFrameInput` -> `QMediaRecorder` on a second
      session (encoding only, never touches the raw screen), with
      `_RegionCropWorker` on its own `QThread` between them.

    `QScreenCapture` has no region support of its own (confirmed by the
    spike: no rect/crop/area method, it captures a whole `QScreen`), so the
    region path picks the screen the rect lies on -- `_screen_for_rect()`
    -- points the capture at it, and crops out of that screen's own
    geometry and device-pixel ratio. It used to assume the primary screen
    for both, which recorded the wrong monitor's pixels for any region not
    on it.

    `_start_full_screen` (`rect is None`) still leaves `QScreenCapture` on
    its default screen: with no rect there is nothing to locate, and the
    UI no longer reaches this path at all -- "Full screen" resolves to the
    monitor under the cursor and comes through as an ordinary rect.

    Deliberately does not read either of ticket 9's Settings rows the way
    `GnomeScreencastBackend` does. Frame rate: there is none to request.
    `QScreenCapture` delivers a frame when the screen changes, up to about
    30 a second, and each is written at its own capture time (see
    `_start_region` for the measured numbers). Draw-cursor: `QScreenCapture`
    exposes no such toggle at all -- there is nothing here to wire it to,
    not an oversight.

    Every Qt object involved is built by a constructor-injectable factory
    (`screen_capture_factory`, `capture_session_factory`,
    `recorder_factory`, `video_sink_factory`, `video_frame_input_factory`,
    `thread_factory`), all defaulting to the real Qt classes, so tests can
    substitute fakes -- there is no way to make `QScreenCapture` produce a
    real frame stream under `QT_QPA_PLATFORM=offscreen` with no real
    desktop behind it, the same reason `GnomeScreencastBackend`'s tests
    monkeypatch `open_dbus_connection` rather than talk to a real session
    bus.
    """

    def __init__(
        self,
        screen_capture_factory=QScreenCapture,
        capture_session_factory=QMediaCaptureSession,
        recorder_factory=QMediaRecorder,
        video_sink_factory=QVideoSink,
        video_frame_input_factory=QVideoFrameInput,
        thread_factory=QThread,
        audio_input_factory=None,
        finalised_check=None,
        finalise_timeout_seconds: float = 2.0,
        stop_timeout_seconds: float = 10.0,
    ):
        self._screen_capture_factory = screen_capture_factory
        self._capture_session_factory = capture_session_factory
        self._recorder_factory = recorder_factory
        self._video_sink_factory = video_sink_factory
        self._video_frame_input_factory = video_frame_input_factory
        self._thread_factory = thread_factory
        self._audio_input_factory = (
            audio_input_factory
            if audio_input_factory is not None
            else lambda: QAudioInput(QMediaDevices.defaultAudioInput())
        )
        # The live QAudioInput, if this recording has one. Held for the
        # recording's lifetime: a session does not keep its input alive, and
        # a collected one ends the audio track without a word.
        self._audio_input = None
        # What says the file stop() is about to hand back is whole, and how
        # long a recorder that has already stopped is given to make it so
        # -- see _wait_for_stopped(). Injected like the factories above: a
        # fake recorder writes no file for the real check to read.
        self._finalised_check = (
            finalised_check if finalised_check is not None else _mp4_is_finalised
        )
        self._finalise_timeout_seconds = finalise_timeout_seconds
        # The file being written, for that check.
        self._path: str | None = None
        # How long stop() waits for the recorder to say it has stopped
        # before calling the recording incomplete. Measured on Windows 11
        # (Qt 6.11, 3s recordings up to 2560x1440) that takes 20-40ms; the
        # rest is room for a long recording on a slow disk, because running
        # out of it now fails the recording rather than passing it off as
        # finished.
        self._stop_timeout_seconds = stop_timeout_seconds

        # Full screen: one session, no interception.
        self._session = None
        self._screen_capture = None
        self._recorder = None

        # Region: capture-only session, encode-only session, and the
        # worker thread that bridges them. `_worker_thread` being set is
        # what `stop()` uses to tell which path is live.
        self._capture_session = None
        self._video_sink = None
        self._encode_session = None
        self._frame_input = None
        self._worker = None
        self._worker_thread = None

        # Failures reported *after* start() returned. Both start paths
        # check this list once, immediately after record(), which catches
        # only what Qt reported synchronously -- and the encoder failure
        # that mattered most did not arrive until later (see stop()).
        self._errors: list[str] = []

    def name(self) -> str:
        return "qt-native"

    def is_available(self) -> bool:
        return platform.is_windows()

    def unavailable_reason(self) -> str | None:
        return None if self.is_available() else "qt-native recording is Windows-only"

    # Both paths pause -- see `pause()`/`resume()` below for how each
    # actually does it.
    can_pause = True

    def _media_format(self) -> QMediaFormat:
        """MPEG4/H264, explicitly -- not left to default-construct.

        This exact combination is what the spike verified plays back with
        no external ffmpeg, using PyQt6's bundled FFmpeg-backend media
        plugin. An unset/auto format is how a build would quietly stop
        being the thing the spike actually validated.
        """
        media_format = QMediaFormat(QMediaFormat.FileFormat.MPEG4)
        media_format.setVideoCodec(QMediaFormat.VideoCodec.H264)
        if self.audio_source != AUDIO_OFF:
            # Named for the same reason the video codec is: AAC in MP4 is
            # what plays everywhere, and a default Qt picks is a default Qt
            # can change.
            media_format.setAudioCodec(QMediaFormat.AudioCodec.AAC)
        return media_format

    def _build_audio_input(self):
        """The `QAudioInput` for `audio_source`, or None for no audio.

        Raises rather than quietly recording without sound: the bar greys a
        source this machine cannot record (`Platform.
        audio_source_unavailable_reason`), so reaching here with one means
        something upstream went wrong, and a silent file would hide it.
        """
        if self.audio_source == AUDIO_OFF:
            return None
        if self.audio_source != AUDIO_MIC:
            raise RuntimeError(
                f"qt-native: cannot record {self.audio_source!r} audio on Windows"
            )
        audio_input = self._audio_input_factory()
        if audio_input.device().isNull():
            raise RuntimeError("qt-native: no microphone to record from")
        return audio_input

    def _wire_errors(self, screen_capture, recorder, errors: list[str]) -> None:
        """Collect failures from `screen_capture` and `recorder` into
        `errors`, so `_start_full_screen`/`_start_region` can raise instead
        of returning normally on failure -- same shape as
        `GnomeScreencastBackend.start()` turning a `(success, filename)`
        reply into a `RuntimeError`.

        `QScreenCapture.errorOccurred` connects directly. `QMediaRecorder
        .errorOccurred` does not: connecting *anything* to it -- even a
        bare `print`, with no lambda involved -- raises `TypeError:
        connect() failed between (QMediaRecorder::Error,QString) and
        unislot()` in this PyQt6 6.11.0 / Qt 6.11.1 QtMultimedia build,
        reproduced standalone and independent of the slot's own signature.
        That is a binding-level failure on Qt's side, not a mistake in the
        slot passed here, so the actual plan (wire the signal Qt exposes
        for "the recorder failed") is followed via `errorChanged` instead:
        a plain no-arg NOTIFY signal that connects fine and, confirmed by
        triggering a real recorder error, fires for the exact same
        underlying failure `errorOccurred` would have reported --
        `error()`/`errorString()` read back the same information
        `errorOccurred`'s arguments would have carried.
        """
        screen_capture.errorOccurred.connect(lambda _err, msg: errors.append(msg))

        def _on_recorder_error_changed() -> None:
            if recorder.error() != QMediaRecorder.Error.NoError:
                errors.append(recorder.errorString())

        recorder.errorChanged.connect(_on_recorder_error_changed)

    def start(self, rect: QRectF | None, path: str) -> str:
        """Returns `path` unchanged: unlike GNOME, `QMediaRecorder` writes
        exactly the file it is handed, so there is nothing to correct.
        """
        if rect is None:
            self._start_full_screen(path)
        else:
            self._start_region(rect, path)
        self._path = path
        return path

    def _unwind_failed_start(self, screen_capture, recorder, path: str) -> None:
        """Put back what a failed start had already set in motion.

        A start that raises leaves three things behind if nobody unwinds
        them: a QScreenCapture still active and delivering frames, a
        QMediaRecorder that was told to record, and the file it had already
        opened at `path`. That file is the worst of the three -- Media
        Foundation writes its moov atom on stop, so an abandoned one is a
        sizeable unplayable stub sitting exactly where the user was told
        their recording would be.

        Every step is best-effort and reported rather than raised: this
        runs on the failure path, and a cleanup that raises would replace
        the real error with its own. `RecorderRegistry.start()` is waiting
        to try the next backend with the first error in hand.
        """
        for label, step in (
            ("stop the capture", lambda: screen_capture.setActive(False)),
            ("stop the recorder", lambda: recorder.stop()),
        ):
            try:
                step()
            except (RuntimeError, AttributeError) as exc:  # pragma: no cover - Qt teardown
                print(f"Note: could not {label} after a failed start: {exc}")
        try:
            Path(path).unlink(missing_ok=True)
        except OSError as exc:
            print(f"Note: could not remove the unfinished recording at {path}: {exc}")

    def _start_full_screen(self, path: str) -> None:
        session = self._capture_session_factory()
        screen_capture = self._screen_capture_factory()
        recorder = self._recorder_factory()
        recorder.setMediaFormat(self._media_format())
        recorder.setOutputLocation(QUrl.fromLocalFile(path))

        errors: list[str] = self._errors
        errors.clear()
        self._wire_errors(screen_capture, recorder, errors)

        audio_input = self._build_audio_input()
        session.setScreenCapture(screen_capture)
        if audio_input is not None:
            session.setAudioInput(audio_input)
        session.setRecorder(recorder)
        screen_capture.setActive(True)
        recorder.record()

        if errors:
            self._unwind_failed_start(screen_capture, recorder, path)
            raise RuntimeError(f"qt-native: {errors[0]}")

        self._audio_input = audio_input
        self._session = session
        self._screen_capture = screen_capture
        self._recorder = recorder

    def _start_region(self, rect: QRectF, path: str) -> None:
        """Wire and start the region (crop) path -- see the class
        docstring's two-session description.

        `recorder.setVideoFrameRate()` is never called. The file's frame
        rate is whatever the frames' own timestamps make it: measured on
        Windows 11 (PyQt6 6.11.0), 28-30 frames a second while the screen
        is changing and about 10 while it is still, in a track whose
        timescale (119000 on a 119Hz monitor) comes from the stream frame
        rate each frame already carries.

        This used to measure the arrival rate over the first 15 frames and
        hand it to the recorder, about 0.6s after `record()`. That did
        nothing: the recorder reported the new value back (rounded to a
        whole number), and files recorded with and without the call had
        the same timescale and the same frame timing. Setting a rate
        *before* `record()` does reach the file -- it changes the
        timescale and nothing else -- but there is no real rate to give
        before a frame has arrived, and `QScreen.refreshRate()` is the
        display's nominal Hz, not what `QScreenCapture` delivers.
        """
        # The screen the region is on, not the primary one. These two
        # calls are a pair: `setScreen()` below decides which monitor's
        # pixels arrive, and this geometry/DPR decides where in them to
        # crop. Point them at different screens and the crop is taken at
        # the right offsets out of the wrong monitor -- which is what this
        # did, so a region dragged on a second display recorded the
        # primary one, and (since full screen became an ordinary rect)
        # so did "Full screen" on any non-primary monitor.
        screen = _screen_for_rect(rect)
        pixel_rect = _rect_to_screen_pixels(
            rect, QRectF(screen.geometry()), screen.devicePixelRatio()
        )

        capture_session = self._capture_session_factory()
        screen_capture = self._screen_capture_factory()
        video_sink = self._video_sink_factory()

        audio_input = self._build_audio_input()
        encode_session = self._capture_session_factory()
        frame_input = self._video_frame_input_factory()
        recorder = self._recorder_factory()
        recorder.setMediaFormat(self._media_format())
        recorder.setOutputLocation(QUrl.fromLocalFile(path))

        errors: list[str] = self._errors
        errors.clear()
        self._wire_errors(screen_capture, recorder, errors)

        worker = _RegionCropWorker(frame_input, pixel_rect)
        worker_thread = self._thread_factory()
        worker.moveToThread(worker_thread)
        # Explicit QueuedConnection rather than relying on Qt's implicit
        # auto-connect (which would already queue, since emitter and
        # worker end up on different threads) -- so a later refactor that
        # accidentally constructs the worker on the wrong thread doesn't
        # silently regress the crop back onto the delivery thread.
        video_sink.videoFrameChanged.connect(
            worker.on_frame, Qt.ConnectionType.QueuedConnection
        )
        frame_input.readyToSendVideoFrame.connect(
            worker.on_ready_to_send, Qt.ConnectionType.QueuedConnection
        )

        worker_thread.start()

        capture_session.setScreenCapture(screen_capture)
        capture_session.setVideoSink(video_sink)
        encode_session.setVideoFrameInput(frame_input)
        if audio_input is not None:
            # On the encoding session, beside the cropped frames: the
            # capture session only feeds the sink and never reaches a file.
            encode_session.setAudioInput(audio_input)
        encode_session.setRecorder(recorder)

        # Before setActive: an active capture is already delivering frames
        # from whichever screen it defaulted to, so setting it afterwards
        # would leak a few frames of the wrong monitor into the file.
        screen_capture.setScreen(screen)
        screen_capture.setActive(True)
        recorder.record()

        if errors:
            # Everything this method started, unwound in reverse -- the
            # worker thread was the only one being stopped, which left an
            # active QScreenCapture delivering frames to a recorder nobody
            # would stop, and a file at `path` that Media Foundation had
            # opened and never finalised: no moov atom, so unplayable and
            # zero use to anyone who found it. GnomeScreencastBackend's
            # _start_piece already unwinds this way.
            self._unwind_failed_start(screen_capture, recorder, path)
            worker_thread.quit()
            worker_thread.wait()
            raise RuntimeError(f"qt-native: {errors[0]}")

        self._audio_input = audio_input
        self._capture_session = capture_session
        self._screen_capture = screen_capture
        self._video_sink = video_sink
        self._encode_session = encode_session
        self._frame_input = frame_input
        self._recorder = recorder
        self._worker = worker
        self._worker_thread = worker_thread

    def pause(self) -> bool:
        """Pause the recording in progress and report whether it actually
        did (`RecordingBackend.can_pause`'s contract).

        The region path always succeeds: `_RegionCropWorker` is the only
        thing standing between `QScreenCapture` and the encoder, so
        pausing it -- simply not forwarding frames -- can't be refused.
        The full-screen path has no such worker in front of it, so it
        hands off to `QMediaRecorder.pause()` directly and reads
        `recorderState()` back afterwards rather than trusting the call:
        Qt documents `pause()` as best-effort, silently doing nothing on a
        backend that can't honour it, and a caller that assumed success
        would show the bar as paused over a recording that never stopped.
        """
        if self._worker is not None:
            self._worker.pause()
            if self._audio_input is not None:
                # Verified for the same reason the full-screen path below
                # verifies: with audio the recorder is genuinely paused, not
                # merely starved of frames, and Qt's pause() is documented as
                # best-effort. Returning True unchecked showed the bar as
                # paused while the microphone kept recording -- which is the
                # one thing worse than a pause that refuses.
                self._recorder.pause()
                return (
                    self._recorder.recorderState()
                    == QMediaRecorder.RecorderState.PausedState
                )
            return True
        if self._recorder is not None:
            self._recorder.pause()
            return self._recorder.recorderState() == QMediaRecorder.RecorderState.PausedState
        return False

    def resume(self) -> None:
        """Resume a recording paused by `pause()`."""
        if self._worker is not None:
            if self._audio_input is not None:
                self._recorder.record()
            self._worker.resume()
            return
        if self._recorder is not None:
            self._recorder.record()

    def stop(self) -> None:
        """End the recording, and raise if the recorder reported a failure
        at any point -- not just in the instant after `record()`.

        Both start paths already check for a synchronous failure, but a
        recorder can fail well after `record()` returns and go on reporting
        `RecordingState` for a while before dropping to `StoppedState` on
        its own. That is not hypothetical: a cropped frame carrying a
        stream frame rate of 0 made Media Foundation's H264 encoder refuse
        to initialize on the *first* frame, and the whole failure surfaced
        as `ResourceError: Could not initialize encoder` some milliseconds
        after a `start()` that had already returned happily. The result was
        a 0-byte file, an app that showed a HUD counting up over a
        recording that did not exist, and a toast naming a file nobody had
        written. Whatever else is wrong, a recording that failed must not
        end quietly.
        """
        self._tear_down(keep_file=True)

        if self._errors:
            failure = self._errors[0]
            self._errors = []
            raise RuntimeError(f"qt-native: {failure}")

    def discard(self) -> None:
        """End the recording to throw it away.

        The same teardown as `stop()` without either thing `stop()` does
        for the file's sake: no wait for it to be whole, and no report of
        what the encoder said about it -- the caller deletes it next.

        The wait for `StoppedState` stays. Until then the recorder has the
        file open, and Windows refuses to delete an open file; a recorder
        that never gets there is the one failure a discard still raises,
        because the caller's delete is about to fail.
        """
        stopped = self._tear_down(keep_file=False)
        self._errors = []
        if not stopped:
            raise RuntimeError(
                "qt-native: the recorder still has the file open, so it "
                "cannot be removed yet"
            )

    def _tear_down(self, *, keep_file: bool) -> bool:
        """Stop whichever path is live and let go of everything it built.
        Returns whether the recorder actually stopped."""
        if self._worker_thread is not None:
            stopped = self._stop_region(keep_file)
        else:
            stopped = self._stop_full_screen(keep_file)
        self._path = None
        return stopped

    def _stop_full_screen(self, keep_file: bool) -> bool:
        stopped = True
        if self._screen_capture is not None:
            self._screen_capture.setActive(False)
        if self._recorder is not None:
            self._recorder.stop()
            stopped = self._wait_for_stopped(self._recorder, keep_file=keep_file)
        self._session = None
        self._screen_capture = None
        self._recorder = None
        self._audio_input = None
        return stopped

    def _stop_region(self, keep_file: bool) -> bool:
        # Opposite order from _start_region's wiring: stop new frames from
        # arriving first, then unwind the worker thread (so no crop is
        # left mid-flight when the recorder goes away), then stop the
        # recorder last. Stopping the recorder first would race a queued
        # frame still landing after encoding has ended.
        if self._screen_capture is not None:
            self._screen_capture.setActive(False)
        if self._video_sink is not None and self._worker is not None:
            try:
                self._video_sink.videoFrameChanged.disconnect(self._worker.on_frame)
            except TypeError:
                pass  # already disconnected -- nothing left to do
        if self._worker_thread is not None:
            self._worker_thread.quit()
            self._worker_thread.wait()
        stopped = True
        if self._recorder is not None:
            self._recorder.stop()
            stopped = self._wait_for_stopped(self._recorder, keep_file=keep_file)

        self._capture_session = None
        self._screen_capture = None
        self._video_sink = None
        self._encode_session = None
        self._frame_input = None
        self._recorder = None
        self._worker = None
        self._worker_thread = None
        self._audio_input = None
        return stopped

    def _wait_for_stopped(
        self,
        recorder: QMediaRecorder,
        *,
        keep_file: bool,
        poll_interval: float = 0.005,
    ) -> bool:
        """Block until `recorder.recorderState()` reaches `StoppedState`
        and, when `keep_file`, the file it wrote is whole. Returns whether
        the recorder stopped.

        `QMediaRecorder.stop()` is not documented as synchronous, and a
        playable file needs the container's moov atom written before
        `stop()` returns -- so the first loop checks state rather than
        assuming. Polling needs an actual `time.sleep()` between checks,
        not just repeated `processEvents()` calls with no pause between
        them -- confirmed by hand that spinning `processEvents()` back to
        back with no sleep never once observes the state change, even
        after 50 calls, because the real transition happens on a worker
        thread that needs actual elapsed wall time to post its result
        back, not just event-loop turns to *deliver* one if it were
        already queued. `recorderStateChanged` cannot be waited on
        instead: connecting anything to it raises in this PyQt6 build
        (see `_wire_errors()`).

        This used to hold for a fixed second after `StoppedState`, on the
        strength of one file that came back "moov atom not found" when
        opened straight away. Measured since, on Windows 11 with PyQt6
        6.11.0 over 13 recordings (1.5-3s, 1280x720 and 2560x1440, both
        paths): `StoppedState` arrived 20-41ms after `stop()`, and every
        file already had its moov atom, opened in `QMediaPlayer` at once,
        and was byte-for-byte the same a second later. So the second is
        gone, and what it was guarding is checked directly instead: the
        file is read for its moov atom (`_finalised_check`), and only one
        that lacks it is waited on, for at most
        `_finalise_timeout_seconds`.

        Bounded rather than looped forever. A recorder that never reports
        `StoppedState` within `_stop_timeout_seconds`, or a file still not
        whole after the second wait, is recorded in `_errors`, which
        `stop()` raises from once the teardown is done: returning as
        though it had worked landed an unplayable file as a saved
        recording.
        """
        app = QCoreApplication.instance()
        if app is None:
            return True

        deadline = time.monotonic() + self._stop_timeout_seconds
        reached_stopped = False
        while time.monotonic() < deadline:
            app.processEvents()
            if recorder.recorderState() == QMediaRecorder.RecorderState.StoppedState:
                reached_stopped = True
                break
            time.sleep(poll_interval)

        if not reached_stopped:
            self._errors.append(
                "the recorder had not finished writing the file after "
                f"{self._stop_timeout_seconds:g}s, so the recording may be incomplete"
            )
            return False
        if not keep_file or self._errors:
            # A file about to be deleted need not be whole. And where the
            # recorder already said what went wrong, a file it failed to
            # write is not going to become whole by waiting.
            return True

        finalise_deadline = time.monotonic() + self._finalise_timeout_seconds
        while not self._finalised_check(self._path):
            if time.monotonic() >= finalise_deadline:
                self._errors.append(
                    "the recorder stopped without finishing the file, so the "
                    "recording will not play"
                )
                return True
            app.processEvents()
            time.sleep(poll_interval)
        return True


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


def build_windows_registry() -> RecorderRegistry:
    """The real Windows `RecorderRegistry`.

    One backend today, mirroring `build_linux_registry()`'s shape.
    """
    registry = RecorderRegistry()
    registry.add(WindowsRecorderBackend())
    return registry
