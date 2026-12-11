"""Hearing the computer's own sound: what a platform hands a recorder."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


class SoundLost(OSError):
    """The output device could not be listened to, or went away."""


@dataclass(frozen=True)
class SoundFormat:
    """How samples are laid out: interleaved, little-endian. `channel_mask`
    is WAVEFORMATEXTENSIBLE's, 0 where nothing said which speaker is which."""

    rate: int
    channels: int
    bits: int
    is_float: bool
    channel_mask: int = 0

    @property
    def frame_bytes(self) -> int:
        return self.channels * self.bits // 8


@dataclass(frozen=True)
class SoundPacket:
    """Sound as it was played. `at` is when its first frame was, on
    `time.perf_counter`'s clock. `data` is None for silence."""

    at: float
    frames: int
    data: bytes | None


@dataclass(frozen=True)
class Microphone:
    """An input device a recording can listen to. `id` is what the recorder
    is handed, `name` what the user is shown."""

    id: str
    name: str


class SoundSource(ABC):
    """One open output device. Opened, read and closed on one thread."""

    format: SoundFormat

    @abstractmethod
    def read(self) -> list[SoundPacket]:
        """What was played since the last call, without waiting for more.
        Nothing at all while nothing plays. Raises `SoundLost`."""

    @abstractmethod
    def moved(self) -> bool:
        """Whether sound goes to another device now. Raises `SoundLost`
        when there is none for it to go to."""

    @abstractmethod
    def close(self) -> None:
        """Let go of the device. Never raises."""
