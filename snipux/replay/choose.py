"""Which replay buffer goes with the recorder this platform records with.

The platform has already chosen its recorders
(`platform.current.build_recording_registry()`); this only says how each
keeps a replay.
"""

from __future__ import annotations

from snipux import ffmpeg, platform
from snipux.i18n import tr
from snipux.platform import packages
from snipux.recording import RecorderRegistry
from snipux.recording.gpu_screen_recorder import GpuScreenRecorderBackend

from .buffer import ReplayBuffer
from .gsr import GsrReplayBuffer
from .segmented import SegmentedReplay

# `recording.windows.fast.FastWindowsRecorder.name()`.
FAST_WINDOWS_RECORDER = "ffmpeg-ddagrab"


def system_ffmpeg() -> str | None:
    found = ffmpeg.probe()
    return None if found is None else found.binary


def no_ffmpeg_reason() -> str:
    """Said where a replay made of pieces has nothing to join them with."""
    reason = tr(
        "Instant replay here keeps short pieces and joins them when you save, "
        "which needs ffmpeg installed."
    )
    return packages.with_ffmpeg_command(reason) if platform.is_linux() else reason


def buffer_for(registry: RecorderRegistry | None) -> ReplayBuffer | None:
    """The first recorder that could run now, as a replay buffer; None
    where there is none."""
    if registry is None:
        return None
    available = registry.available()
    if not available:
        return None
    backend = available[0]
    if isinstance(backend, GpuScreenRecorderBackend):
        return GsrReplayBuffer()
    if backend.name() == FAST_WINDOWS_RECORDER:
        # Imported here: it brings the Windows recorders with it.
        from .fast_ring import FastReplay

        return FastReplay()
    return SegmentedReplay(
        type(backend), ffmpeg=system_ffmpeg, no_ffmpeg_reason=no_ffmpeg_reason()
    )
