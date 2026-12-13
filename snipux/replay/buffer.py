"""What an instant-replay buffer is: a recorder that keeps only the last few
minutes, and hands them over when asked."""

from __future__ import annotations

import shutil
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QRectF

from .choices import ReplaySettings


class ReplayError(RuntimeError):
    """Said to the user as it is."""


@dataclass(frozen=True)
class ReplayTarget:
    """What is recorded. `rect` is in absolute logical virtual-desktop
    coordinates; `native_px` is the same area in the screen's own (physical)
    pixels, which is what the output size is worked out from."""

    rect: QRectF
    native_px: tuple[int, int]
    # Every monitor, where the recorder can take them in one.
    whole_desktop: bool = False


@dataclass
class Snapshot:
    """What the buffer held when Save was asked for, out of its hands: files
    the buffer will not delete, in `folder`, oldest first."""

    files: list[Path]
    seconds: list[float]
    folder: Path
    extension: str
    # Where each file's own pixels came from (logical virtual desktop).
    target: ReplayTarget | None = None

    @property
    def total_seconds(self) -> float:
        return sum(self.seconds)

    def discard(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)


@dataclass(frozen=True)
class Joined:
    """One file that ends where the buffer did, and how many seconds at its
    start are more than was asked for."""

    path: Path
    excess_seconds: float


class ReplayBuffer(ABC):
    """Started with the settings and the area to record, into a folder of
    its own that nothing else writes in."""

    # Whether every call may be made from a worker thread. Opt-in, as for
    # `RecordingBackend.starts_off_thread`: a Qt recorder's objects belong
    # to the thread that made them.
    off_thread: bool = False
    # Whether it must give way while a normal recording runs: two recordings
    # of the screen through the same recorder.
    clashes_with_recording: bool = False
    records_all_monitors: bool = True
    # Whether it acts on the resolution and quality, or picks its own.
    controls_size_and_quality: bool = True
    # How often `roll()` is to be called; None where it never is.
    segment_seconds: float | None = None

    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    def is_available(self) -> bool: ...

    def unavailable_reason(self) -> str | None:
        return None

    @abstractmethod
    def start(self, settings: ReplaySettings, target: ReplayTarget, folder: Path) -> None:
        """Begin keeping the last `settings.keep_seconds`; raise if it cannot."""

    @abstractmethod
    def is_running(self) -> bool:
        """False once it has stopped by itself."""

    @abstractmethod
    def buffered_seconds(self) -> float:
        """How much a save would have now."""

    def roll(self) -> None:
        """Start the next piece. Only for a buffer made of pieces."""

    def hold(self) -> None:
        """Stop recording for now, keeping what there is."""

    def release(self) -> None:
        """Go on recording after `hold()`."""

    @abstractmethod
    def snapshot(self) -> Snapshot:
        """Everything buffered up to now, as files of the caller's."""

    @abstractmethod
    def join(self, snapshot: Snapshot, seconds: float) -> Joined:
        """At least the last `seconds` of `snapshot` as one file in its
        folder."""

    @abstractmethod
    def stop(self) -> None:
        """Stop recording and delete everything it kept."""
