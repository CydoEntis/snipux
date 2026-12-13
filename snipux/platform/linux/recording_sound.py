"""Whether a Linux recording can carry sound: part of `LinuxPlatform`."""

from __future__ import annotations

from snipux import capture, ffmpeg
from snipux.i18n import tr
from snipux.recording.gsr_launcher import GsrLauncher

from .. import packages


class RecordingSound:
    """gpu-screen-recorder, its own binary or the Flatpak's, records sound
    itself; GNOME's recorder needs a system ffmpeg beside it."""

    def _records_with_gpu_screen_recorder(self) -> bool:
        return (
            capture.detect_session_type() == "wayland"
            and GsrLauncher().found()
        )

    def records_audio(self) -> bool:
        """Whether the selected Linux recording route can carry sound."""
        if self._records_with_gpu_screen_recorder():
            return True
        capabilities = ffmpeg.probe()
        return capabilities is not None and capabilities.records_sound

    def audio_unavailable_reason(self) -> str:
        if self._records_with_gpu_screen_recorder():
            return ""
        capabilities = ffmpeg.probe()
        if capabilities is None:
            return packages.with_ffmpeg_command(tr(
                "Recording sound on Linux needs ffmpeg installed -- GNOME's "
                "screen recorder has no audio of its own."
            ))
        if capabilities.records_sound:
            return ""
        return tr(
            "This ffmpeg cannot record sound: it needs PulseAudio input and "
            "the Opus encoder."
        )
