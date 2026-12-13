"""Instant replay with the fast Windows recorder: one ffmpeg grabbing on the
graphics card and writing 20-second pieces itself (the segment muxer), with
no gap between them, the oldest deleted as the newest come.

A save stops that ffmpeg, so its last piece is finished, keeps everything,
and starts another -- a second or so not recorded, at the moment of the
save. A normal recording does the same, for as long as it lasts: the two do
not share the screen grab (`clashes_with_recording`).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from snipux.i18n import tr
from snipux.recording.windows.fast import mux, probe
from snipux.recording.windows.fast.area import area_for
from snipux.recording.windows.fast.command import Grab, ring_command
from snipux.recording.windows.fast.process import FfmpegRun
from snipux.recording.windows.fast.sound import sound_for
from snipux.recording.windows.fast.take import STOP_SECONDS, first_that_writes
from snipux.recording.windows.sound.wave_pieces import WavePieces

from .buffer import Joined, ReplayBuffer, ReplayError, ReplayTarget, Snapshot
from .choices import SEGMENT_SECONDS, ReplaySettings, output_size, video_kbps
from .ring import Segment, SegmentRing
from .ring_takes import (
    KEYFRAME_SECONDS, Listed, RingTake, cut_at_keyframe, joined_entries, keep_copies,
    listed_pieces, sound_for_piece,
)

_PROBE_SECONDS = 30.0


@dataclass
class RingSnapshot(Snapshot):
    # Per file, per track: the stretches of sound kept with it, or None.
    sound: list = field(default_factory=list)


def _outputs():
    from snipux.platform.windows import dxgi_outputs

    return dxgi_outputs.outputs()


class FastReplay(ReplayBuffer):
    off_thread = True
    clashes_with_recording = True
    records_all_monitors = False
    segment_seconds = SEGMENT_SECONDS

    def __init__(self, *, popen=None, run=None, outputs=_outputs, clock=time.perf_counter,
                 system_sound=None):
        import subprocess

        self._popen = popen or subprocess.Popen
        self._run = run or subprocess.run
        self._outputs = outputs
        self._clock = clock
        self._system_sound = system_sound
        self._ring = SegmentRing(0)
        self._listed: dict[Path, Listed] = {}
        self._takes: dict[int, RingTake] = {}
        self._current = None  # (FfmpegRun, RingTake, sound, began)
        self._broken = False
        self._held = False
        self._binary = ""
        self._encoders: list = []
        self._saves = 0
        self._settings: ReplaySettings | None = None
        self._folder: Path | None = None
        self._target: ReplayTarget | None = None
        self._grab: Grab | None = None

    def name(self) -> str:
        return "ffmpeg-ddagrab"

    def is_available(self) -> bool:
        found = probe.result()
        return found is None or found.usable

    def unavailable_reason(self) -> str | None:
        return None if self.is_available() else _no_encoder()

    def start(self, settings: ReplaySettings, target: ReplayTarget, folder: Path) -> None:
        probe.start()
        found = probe.result(_PROBE_SECONDS)
        if found is None or not found.usable:
            raise ReplayError(_no_encoder())
        folder.mkdir(parents=True, exist_ok=True)
        self._settings, self._folder, self._target = settings, folder, target
        self._binary, self._encoders = found.binary, list(found.encoders)
        self._grab = self._grab_for(settings, target, found.scales)
        self._ring = SegmentRing(settings.keep_seconds)
        self._broken = self._held = False
        self._start_take()

    def _grab_for(self, settings: ReplaySettings, target: ReplayTarget, scales: bool) -> Grab:
        """The whole monitor `target` is: the one whose physical corner is
        its logical one, as Qt places screens (`area.py`). Worked out without
        Qt, since this runs on the replay's own thread."""
        rect = target.rect
        corner = (round(rect.x()), round(rect.y()))
        ratio = target.native_px[0] / rect.width() if rect.width() else 1.0
        try:
            area = area_for(rect, rect, ratio, corner, self._outputs())
        except RuntimeError as exc:
            raise ReplayError(str(exc)) from exc
        size = output_size(settings.resolution, (area.width, area.height)) if scales else None
        recorded = size or (area.width, area.height)
        kbps = video_kbps(settings.quality, settings.frame_rate, recorded)
        return Grab(area, settings.frame_rate, settings.draw_cursor, size, kbps, KEYFRAME_SECONDS)

    def _start_take(self) -> None:
        number = max(self._takes, default=0) + 1
        stem = self._folder / f"take-{number:04d}"
        take = RingTake(number, Path(f"{stem}.csv"))
        sound, take.tracks = sound_for(
            self._settings.sound, self._settings.microphone,
            lambda name: WavePieces(f"{stem}.{name}", SEGMENT_SECONDS),
            **({} if self._system_sound is None else {"system_sound": self._system_sound}),
        )
        self._takes[number] = take
        if sound is not None:
            sound.start()
        began = self._clock()
        if sound is not None:
            sound.begin(began)
        try:
            run = first_that_writes(
                self._encoders, lambda encoder: self._take_run(encoder, stem), lambda: None
            )
        except RuntimeError as exc:
            self._lose_take(take, sound)
            raise ReplayError(tr("The fast recorder could not start: {problem}", problem=exc))
        self._current = (run, take, sound, began)

    def _take_run(self, encoder, stem: Path) -> FfmpegRun:
        command = ring_command(
            self._binary, self._grab, encoder, f"{stem}-%05d.mp4", f"{stem}.csv",
            f"{stem}.progress.txt", SEGMENT_SECONDS,
        )
        return FfmpegRun(
            command, Path(f"{stem}.progress.txt"), Path(f"{stem}.log.txt"), popen=self._popen
        )

    def _end_take(self) -> None:
        if self._current is None:
            return
        run, take, sound, began = self._current
        self._current = None
        ended = self._clock()
        if sound is not None:
            sound.pause()
        run.stop(STOP_SECONDS)
        written = run.seconds_written()
        run.forget_files()
        if sound is not None:
            sound.finish()
        video = 0.0 if written is None else written + 1 / self._grab.frame_rate
        take.lead = max(0.0, (ended - began) - video) if written is not None else 0.0
        self._take_in(listed_pieces(take, self._folder))

    def _lose_take(self, take: RingTake, sound) -> None:
        if sound is not None:
            sound.finish()
        for track in take.tracks:
            track.remove_all()
        take.listing.unlink(missing_ok=True)
        self._takes.pop(take.number, None)

    def _take_in(self, pieces: list[Listed]) -> None:
        for piece in pieces:
            if not piece.path.is_file():
                continue
            self._listed[piece.path] = piece
            for dropped in self._ring.add(Segment(piece.path, piece.seconds)):
                self._listed.pop(dropped.path, None)
        self._drop_old_sound()

    def _drop_old_sound(self) -> None:
        """Each take's sound from before its oldest piece still kept; all of
        an ended take with none kept."""
        current = None if self._current is None else self._current[1].number
        for number, take in list(self._takes.items()):
            starts = [p.start for p in self._listed.values() if p.take == number]
            if starts:
                for track in take.tracks:
                    track.drop_before(min(starts))
            elif number != current:
                self._lose_take(take, None)

    def roll(self) -> None:
        if self._current is not None:
            self._take_in(listed_pieces(self._current[1], self._folder))

    def hold(self) -> None:
        self._held = True
        self._end_take()

    def release(self) -> None:
        if self._held:
            self._held = False
            self._restart()

    def _restart(self) -> None:
        try:
            self._start_take()
        except ReplayError:
            self._broken = True
            raise

    def is_running(self) -> bool:
        if self._broken:
            return False
        return self._held or (self._current is not None and self._current[0].is_running())

    def buffered_seconds(self) -> float:
        recorded = sum(segment.seconds for segment in self._ring.segments)
        if self._current is not None:
            run, take = self._current[0], self._current[1]
            ends = [p.end for p in self._listed.values() if p.take == take.number]
            recorded += max(0.0, (run.seconds_written() or 0.0) - max(ends, default=0.0))
        return min(recorded, float(self._ring.keep_seconds))

    def snapshot(self) -> Snapshot:
        if self._current is None and not self._held:
            raise ReplayError(tr("Instant replay is not running."))
        self._end_take()
        kept = self._kept()
        if not self._held:
            try:
                self._restart()
            except ReplayError as exc:
                # The save goes on; the next check finds the replay stopped.
                print(f"Note: instant replay could not go on: {exc}")
        return kept

    def _kept(self) -> RingSnapshot:
        self._saves += 1
        kept = self._folder / f"saving-{self._saves}"
        kept.mkdir(exist_ok=True)
        copied: dict[Path, Path] = {}
        segments = self._ring.segments
        files = keep_copies([segment.path for segment in segments], kept, copied)
        sound = [self._kept_sound(segment.path, kept, copied) for segment in segments]
        seconds = [segment.seconds for segment in segments]
        return RingSnapshot(files, seconds, kept, "mp4", self._target, sound)

    def _kept_sound(self, path: Path, kept: Path, copied: dict) -> list | None:
        piece = self._listed.get(path)
        take = None if piece is None else self._takes.get(piece.take)
        per_track = None if take is None else sound_for_piece(take, piece)
        if per_track is None:
            return None
        return [
            [(keep_copies([wav], kept, copied)[0], frm, to) for wav, frm, to in stretches]
            for stretches in per_track
        ]

    def join(self, snapshot: Snapshot, seconds: float) -> Joined:
        """The newest pieces back to `seconds`, the picture copied from the
        keyframe at or before where that falls; the second or less more
        than asked for is `excess_seconds`."""
        ring = SegmentRing(float("inf"), remove=lambda _path: None)
        for path, length in zip(snapshot.files, snapshot.seconds):
            ring.add(Segment(path, length))
        tail = ring.last(seconds)
        if not tail.segments:
            raise ReplayError(tr("Nothing has been recorded yet."))
        inpoint = cut_at_keyframe(tail.inpoint)
        sound = getattr(snapshot, "sound", [])[-len(tail.segments):]
        video, tracks = joined_entries([s.path for s in tail.segments], sound, inpoint)
        output = snapshot.folder / "replay.mp4"
        failed = mux.join(self._binary, video, tracks, output, run=self._run)
        if failed and tracks:
            print(f"Note: the replay's sound could not be put in: {failed}")
            failed = mux.join(self._binary, video, [], output, run=self._run)
        if failed:
            raise ReplayError(tr("Could not join the replay: {problem}", problem=failed))
        return Joined(output, tail.inpoint - inpoint)

    def stop(self) -> None:
        if self._current is not None:
            run, take, sound, _began = self._current
            self._current = None
            run.kill()
            run.forget_files()
            self._lose_take(take, sound)
        for take in list(self._takes.values()):
            self._lose_take(take, None)
        self._listed.clear()
        self._ring.clear()


def _no_encoder() -> str:
    return tr(
        "ffmpeg found no graphics card encoder that works here. Turn instant "
        "replay off and on again to use the standard recorder."
    )
