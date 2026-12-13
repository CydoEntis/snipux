"""Recording a Wayland region with gpu-screen-recorder."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QRectF

from snipux.i18n import tr

from . import gsr_launcher
from .backend import RecordingBackend
from .gsr_launcher import FLATPAK_ID, GsrLauncher
from .mp4 import mp4_is_finalised
from .options import AUDIO_BOTH, AUDIO_MIC, AUDIO_SYSTEM


def _linux_install_hint(package: str) -> str:
    """A package-manager-specific command, with a portable fallback."""
    if shutil.which("pacman"):
        return f"sudo pacman -S {package}"
    if shutil.which("apt-get"):
        return f"sudo apt install {package}"
    if shutil.which("dnf"):
        return f"sudo dnf install {package}"
    return tr("install the {package} package", package=package)


# gpu-screen-recorder's pause/resume toggle. Looked up rather than named:
# Windows' `signal` has no SIGUSR2, and this module is imported there too
# (its tests run on the Windows runner with the platform faked).
_GSR_PAUSE_SIGNAL = getattr(signal, "SIGUSR2", None)


def region_argument(rect: QRectF) -> str:
    """`-w`'s WxH+X+Y for `rect`, in compositor-logical coordinates."""
    left = round(rect.left())
    top = round(rect.top())
    right = round(rect.left() + rect.width())
    bottom = round(rect.top() + rect.height())
    return f"{right - left}x{bottom - top}+{left}+{top}"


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
    mixes_sound = True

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
        self._launcher = GsrLauncher(self._which)
        self._clock = clock
        self._process = None
        self._flatpak = False
        self._path: str | None = None
        self._stderr = None
        self._paused = False

    def name(self) -> str:
        return "gpu-screen-recorder"

    def is_available(self) -> bool:
        return (
            os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
            and self._launcher.found()
        )

    def unavailable_reason(self) -> str | None:
        if os.environ.get("XDG_SESSION_TYPE", "").lower() != "wayland":
            return "not a Wayland session"
        if self._launcher.found():
            return None
        if self._which("flatpak") is not None:
            # Bazzite and the other image-based desktops: a package is not
            # what their users install, the Flatpak is.
            return tr(
                "gpu-screen-recorder not found; install it with `{command}`",
                command=f"flatpak install flathub {FLATPAK_ID}",
            )
        return tr(
            "gpu-screen-recorder not found; install it with `{command}`",
            command=_linux_install_hint("gpu-screen-recorder"),
        )

    @staticmethod
    def _region(rect: QRectF) -> str:
        return region_argument(rect)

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
            # Other Wayland compositors expose no common monitor geometry
            # API. The portal asks which screen; restoring its session is
            # what makes it ask once, rather than at every recording.
            return ["-w", "portal", "-restore-portal-session", "yes"]
        return ["-w", self._region(rect)]

    def start(self, rect: QRectF | None, path: str) -> str:
        launch = self._launcher.prefix(Path(path).parent)
        if launch is None:
            raise RuntimeError("gpu-screen-recorder disappeared from PATH")
        if self._process is not None:
            raise RuntimeError("gpu-screen-recorder: a recording is already running")

        self._flatpak = self._launcher.is_flatpak()
        command = self._command(launch, rect, path)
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
        if not self._wait_for_file(process, path, stderr):
            self._interrupt(process, self._flatpak)
            stderr.close()
            raise RuntimeError("gpu-screen-recorder did not create its output file")
        self._process = process
        self._path = path
        self._stderr = stderr
        return path

    def _command(self, launch: list[str], rect: QRectF | None, path: str) -> list[str]:
        command = [
            *launch,
            *self._target_arguments(rect),
            "-k", "auto",
            "-f", str(self.options.frame_rate),
            "-fm", "cfr",
            "-fallback-cpu-encoding", "yes",
            "-cursor", "yes" if self.options.draw_cursor else "no",
        ]
        for track in self._audio_tracks():
            command += ["-a", track]
        if self._audio_tracks():
            command += ["-ac", "aac"]
        return [*command, "-o", path]

    def _audio_tracks(self) -> list[str]:
        """What each `-a` takes, one track apiece; devices joined by "|" are
        mixed into one. Both sources are three tracks: the two mixed, which
        is the one any player plays, then the computer's sound and the
        microphone alone, which are what the editor splits them with. The
        order is `player.tracks.SPLIT_LAYOUT`'s."""
        system = "default_output"
        microphone = self.options.microphone or "default_input"
        return {
            AUDIO_SYSTEM: [system],
            AUDIO_MIC: [microphone],
            AUDIO_BOTH: [f"{system}|{microphone}", system, microphone],
        }.get(self.audio_source, [])

    def _wait_for_file(self, process, path: str, stderr) -> bool:
        """Whether the recorder's file appeared within five seconds; raises
        if the recorder went away instead."""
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
                return True
            time.sleep(0.05)
        return False

    @staticmethod
    def _interrupt(process, flatpak: bool) -> None:
        gsr_launcher.send_signal(process, signal.SIGINT, flatpak)
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

    def _toggle_pause(self) -> bool:
        """Send the one signal that both pauses and resumes. False when
        there is no running recorder to send it to."""
        process = self._process
        if _GSR_PAUSE_SIGNAL is None or process is None or process.poll() is not None:
            return False
        try:
            gsr_launcher.send_signal(process, _GSR_PAUSE_SIGNAL, self._flatpak)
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
            self._finish(process, path, stderr)
        finally:
            if stderr is not None:
                stderr.close()

    def _finish(self, process, path: str | None, stderr) -> None:
        """Have the recorder close its file, and raise unless it is whole."""
        if process.poll() is not None:
            # It ended before anyone asked it to. An MP4 is only
            # playable once the recorder has closed it properly, so the
            # file there is not one: reporting it as saved handed the
            # user a video nothing opens.
            raise RuntimeError(
                tr(
                    "gpu-screen-recorder stopped by itself before the recording "
                    "was finished, so the video is incomplete"
                )
                + self._said(stderr)
            )
        gsr_launcher.send_signal(process, signal.SIGINT, self._flatpak)
        try:
            code = process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            raise RuntimeError(
                tr("gpu-screen-recorder did not stop cleanly; the video may be incomplete")
            )
        # Both, because neither is enough: what it exits with after
        # SIGINT is not documented, and an unfinished file it was happy
        # with is not something to second-guess.
        if code != 0 and path is not None and not mp4_is_finalised(path):
            raise RuntimeError(
                tr("gpu-screen-recorder failed ({code}) while finishing the video", code=code)
                + self._said(stderr)
            )
        if path is None or not Path(path).is_file() or Path(path).stat().st_size == 0:
            raise RuntimeError(
                tr("gpu-screen-recorder produced no playable output") + self._said(stderr)
            )

    def discard(self) -> None:
        path = self._path
        try:
            self.stop()
        finally:
            if path is not None:
                Path(path).unlink(missing_ok=True)
