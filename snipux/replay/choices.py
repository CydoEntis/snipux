"""What an instant replay keeps, at what size and quality, and how much disk
that comes to.

The numbers here are the ones the buffer asks its recorder for and the ones
Settings estimates the disk with, so the two cannot disagree.
"""

from __future__ import annotations

from dataclasses import dataclass

# The choices themselves, and checking what is stored against them, are
# `config.replay`'s: config.json is not a backend's to read. The defaults are
# repeated here, as `RecordingOptions` repeats the recording ones.
RESOLUTION_NATIVE = "native"
# The computer's own sound (`recording.AUDIO_SYSTEM`), never the microphone,
# until the user says so.
SOUND_DEFAULT = "system"
# The whole desktop, where the recorder can take it in one.
ALL_MONITORS = ""

# Video bitrate, in kilobits a second, at 1920x1080 and 30 frames a second.
# Other sizes scale it by their share of those pixels, and 60 frames a second
# by half again.
_KBPS_AT_1080P30 = {"low": 3000, "medium": 6000, "high": 12000}
_PIXELS_1080P = 1920 * 1080
# Below about this share of 1080p the encoder needs as much as it does here.
_SMALLEST_SHARE = 0.25
_SIXTY_FPS_FACTOR = 1.5
# Each sound track, as the recorders write it (AAC or Opus at 128k).
AUDIO_KBPS = 128

# How long each piece of a buffer made of pieces is. Shorter loses less when
# a piece fails, longer means fewer joins; half a minute is the shortest
# replay offered.
SEGMENT_SECONDS = 20


@dataclass(frozen=True)
class ReplaySettings:
    keep_seconds: int = 1800
    resolution: str = "1080"
    frame_rate: int = 30
    quality: str = "medium"
    sound: str = SOUND_DEFAULT
    # A monitor by `QScreen.name()`, or `ALL_MONITORS`.
    monitor: str = ALL_MONITORS
    draw_cursor: bool = True
    microphone: str = ""


def output_size(resolution: str, native_px: tuple[int, int]) -> tuple[int, int]:
    """The video's size in pixels, for a recorded area `native_px` (physical
    pixels) across: never larger than it, the same shape, even both ways."""
    width, height = native_px
    if resolution == RESOLUTION_NATIVE or not resolution.isdigit() or height <= 0:
        return _even(width), _even(height)
    target = min(int(resolution), height)
    return _even(round(width * target / height)), _even(target)


def video_kbps(quality: str, frame_rate: int, size_px: tuple[int, int]) -> int:
    base = _KBPS_AT_1080P30.get(quality, _KBPS_AT_1080P30["medium"])
    share = max(size_px[0] * size_px[1] / _PIXELS_1080P, _SMALLEST_SHARE)
    fps = _SIXTY_FPS_FACTOR if frame_rate > 30 else 1.0
    return round(base * share * fps)


def audio_tracks(sound: str) -> int:
    """Both sounds are three tracks: the two mixed, then each alone."""
    return {"system": 1, "mic": 1, "both": 3}.get(sound, 0)


def estimate_bytes(settings: ReplaySettings, native_px: tuple[int, int]) -> int:
    """About how much disk the full buffer takes: the video and its sound for
    `keep_seconds`, and one piece more while the oldest waits to go."""
    size = output_size(settings.resolution, native_px)
    kbps = video_kbps(settings.quality, settings.frame_rate, size)
    kbps += AUDIO_KBPS * audio_tracks(settings.sound)
    seconds = settings.keep_seconds + SEGMENT_SECONDS
    return kbps * 1000 // 8 * seconds


def _even(value: int) -> int:
    """Encoders want both sides even."""
    return max(2, value - value % 2)
