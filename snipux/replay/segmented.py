"""Instant replay from a recorder that has no replay of its own: short pieces
one after another, the oldest deleted, joined on save.

Used for GNOME's screencast and the Windows recorder, each driven through
its ordinary `RecordingBackend` interface. Between one piece and the next
there is a short gap while the recorder stops and starts again -- about half
a second on GNOME, by its own start-up time.
"""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Callable

from snipux.i18n import tr
from snipux.recording import RecordingBackend, RecordingOptions

from .buffer import Joined, ReplayBuffer, ReplayError, ReplayTarget, Snapshot
from .choices import SEGMENT_SECONDS, ReplaySettings, output_size, video_kbps
from .join import join_pieces
from .ring import Segment, SegmentRing


class SegmentedReplay(ReplayBuffer):
    # Its recorder is the one a normal recording uses.
    clashes_with_recording = True
    segment_seconds = SEGMENT_SECONDS

    def __init__(
        self,
        make_backend: Callable[[], RecordingBackend],
        *,
        ffmpeg: Callable[[], str | None],
        no_ffmpeg_reason: str,
        join=join_pieces,
        clock=time.monotonic,
    ):
        self._make_backend = make_backend
        self._probe = make_backend()
        self._ffmpeg = ffmpeg
        self._no_ffmpeg_reason = no_ffmpeg_reason
        self._join = join
        self._clock = clock
        self._backend: RecordingBackend | None = None
        self._ring = SegmentRing(0)
        self._current: tuple[Path, float] | None = None
        self._folder: Path | None = None
        self._target: ReplayTarget | None = None
        self._count = 0
        self._held = False

    @property
    def off_thread(self) -> bool:
        return self._probe.starts_off_thread and self._probe.stops_off_thread

    @property
    def records_all_monitors(self) -> bool:
        return self._probe.records_whole_desktop

    @property
    def controls_size_and_quality(self) -> bool:
        return self._probe.takes_size_and_bitrate

    def name(self) -> str:
        return self._probe.name()

    def is_available(self) -> bool:
        return self._probe.is_available() and self._ffmpeg() is not None

    def unavailable_reason(self) -> str | None:
        if not self._probe.is_available():
            return self._probe.unavailable_reason()
        return None if self._ffmpeg() is not None else self._no_ffmpeg_reason

    def start(self, settings: ReplaySettings, target: ReplayTarget, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        backend = self._make_backend()
        backend.set_options(_options(settings, target))
        backend.set_audio_source(settings.sound)
        self._backend, self._folder, self._target = backend, folder, target
        self._ring = SegmentRing(settings.keep_seconds)
        self._held = False
        self._start_piece()

    def _start_piece(self) -> None:
        self._count += 1
        path = self._folder / f"piece-{self._count:05d}.{self._backend.extension}"
        rect = None if self._target.whole_desktop else self._target.rect
        written = self._backend.start(rect, str(path))
        self._current = (Path(written), self._clock())

    def _end_piece(self) -> None:
        path, began = self._current
        self._current = None
        try:
            self._backend.stop()
        except Exception as exc:  # noqa: BLE001 - one lost piece, said once
            for part in [path, *getattr(exc, "parts", []), *getattr(exc, "sound", [])]:
                Path(part).unlink(missing_ok=True)
            raise ReplayError(tr("A piece of the replay was lost: {problem}", problem=exc))
        self._ring.add(Segment(path, self._clock() - began))

    def roll(self) -> None:
        if self._current is None:
            return
        try:
            self._end_piece()
        finally:
            self._start_piece()

    def hold(self) -> None:
        self._held = True
        if self._current is not None:
            self._end_piece()

    def release(self) -> None:
        if self._held and self._backend is not None:
            self._held = False
            self._start_piece()

    def is_running(self) -> bool:
        if self._backend is None:
            return False
        return self._current is None or self._backend.is_running()

    def buffered_seconds(self) -> float:
        recorded = sum(segment.seconds for segment in self._ring.segments)
        if self._current is not None:
            recorded += self._clock() - self._current[1]
        return min(recorded, float(self._ring.keep_seconds))

    def snapshot(self) -> Snapshot:
        if self._backend is None:
            raise ReplayError(tr("Instant replay is not running."))
        if self._current is not None:
            self.roll()
        kept = self._folder / f"saving-{self._count}"
        kept.mkdir()
        files = [_keep_a_copy(segment.path, kept) for segment in self._ring.segments]
        seconds = [segment.seconds for segment in self._ring.segments]
        return Snapshot(files, seconds, kept, self._backend.extension, self._target)

    def join(self, snapshot: Snapshot, seconds: float) -> Joined:
        binary = self._ffmpeg()
        if binary is None:
            raise ReplayError(self._no_ffmpeg_reason)
        ring = SegmentRing(float("inf"), remove=lambda _path: None)
        for path, length in zip(snapshot.files, snapshot.seconds):
            ring.add(Segment(path, length))
        output = snapshot.folder / f"replay.{snapshot.extension}"
        return Joined(self._join(binary, ring.last(seconds), output), 0.0)

    def stop(self) -> None:
        backend, current = self._backend, self._current
        self._backend = self._current = None
        try:
            if backend is not None and current is not None:
                backend.discard()
        finally:
            if current is not None:
                current[0].unlink(missing_ok=True)
            self._ring.clear()


def _options(settings: ReplaySettings, target: ReplayTarget) -> RecordingOptions:
    size = output_size(settings.resolution, target.native_px)
    return RecordingOptions(
        frame_rate=settings.frame_rate,
        draw_cursor=settings.draw_cursor,
        microphone=settings.microphone,
        video_size=size,
        video_bitrate_kbps=video_kbps(settings.quality, settings.frame_rate, size),
    )


def _keep_a_copy(path: Path, folder: Path) -> Path:
    """A second name for the piece, so the ring deleting its own leaves this
    one; a copy where the disk has no such thing."""
    kept = folder / path.name
    try:
        os.link(path, kept)
    except OSError:
        shutil.copy2(path, kept)
    return kept
