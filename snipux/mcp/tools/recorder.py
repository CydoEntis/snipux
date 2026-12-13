"""The one recording the tools may have going, from start to its file."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from snipux import config, output
from snipux.config.recording import load_recording_microphone
from snipux.design import tokens
from snipux.platform import microphones
from snipux.recording import (
    AUDIO_BOTH, AUDIO_MIC, AUDIO_OFF, AUDIO_SYSTEM, RecordingBackend, RecordingError,
    RecordingOptions, RecordingPartsError,
)
from snipux.recording.frame_rate import frame_rate_for

from ..toolbox import ToolError
from .machine import Machine
from .notes import tell
from .recent import remember
from .targets import Area

AUDIO_CHOICES = (AUDIO_OFF, AUDIO_MIC, AUDIO_SYSTEM, AUDIO_BOTH)
_PARTS = {
    AUDIO_OFF: (), AUDIO_MIC: (AUDIO_MIC,), AUDIO_SYSTEM: (AUDIO_SYSTEM,),
    AUDIO_BOTH: (AUDIO_MIC, AUDIO_SYSTEM),
}
_SOUND_NAMES = {AUDIO_MIC: "the microphone", AUDIO_SYSTEM: "the computer's own sound"}


@dataclass
class _Take:
    backend: RecordingBackend
    path: Path
    area: Area
    started: float  # time.monotonic()


class Recorder:
    def __init__(self, machine: Machine):
        self._machine = machine
        self._take: _Take | None = None

    def start(self, area: Area, audio: str) -> str:
        """Start recording `area` and say what is being recorded where."""
        if self._take is not None:
            raise ToolError(
                f"Snipux is already recording {self._take.area.name} to {self._take.path}. "
                "Stop it with stop_recording first."
            )
        self._check_sound(audio)
        registry = self._machine.recorders()
        path = self._new_path()
        try:
            backend, written = registry.start(area.rect, str(path), audio, self._options(audio, area.rect))
        except RecordingError as exc:
            raise ToolError(f"The recording could not start: {exc}") from exc
        self._take = _Take(backend, Path(written), area, time.monotonic())
        tell(f"started recording {area.name} to {written}")
        return f"Recording {area.name}{_with_sound(backend.audio_source)} to {written}."

    def stop(self) -> str:
        """Stop the recording and say where it is."""
        if self._take is None:
            raise ToolError("Snipux is not recording. Start one with start_recording.")
        take, self._take = self._take, None
        seconds = time.monotonic() - take.started
        ended_early = not take.backend.is_running()
        self._finish(take)
        if take.path.exists():
            remember(take.path)
        tell(f"stopped recording {take.area.name}, saved to {take.path}")
        said = f"Saved {seconds:.1f} seconds of {take.area.name} to {take.path}{_size(take.path)}."
        if ended_early:
            said += " The recorder had stopped by itself before it was asked to."
        warning = take.backend.take_warning()
        return f"{said} {warning}" if warning else said

    def close(self) -> None:
        """At exit: a recording left going is finished, not abandoned with a
        recorder nobody will ever stop."""
        if self._take is not None:
            try:
                self.stop()
            except ToolError as exc:
                tell(str(exc))

    def _check_sound(self, audio: str) -> None:
        for part in _PARTS[audio]:
            reason = self._machine.system.audio_source_unavailable_reason(part)
            if reason:
                raise ToolError(f"Snipux cannot record {_SOUND_NAMES[part]} here: {reason}")

    def _new_path(self) -> Path:
        try:
            return output._unused_path(
                config.load_recording_folder(),
                config.load_recording_filename_pattern(),
                self._machine.system.recording_extension(),
                tokens.RECORDING_FILENAME_DEFAULT,
            )
        except OSError as exc:
            raise ToolError(f"There is nowhere to save a recording: {exc}") from exc

    @staticmethod
    def _options(audio: str, rect) -> RecordingOptions:
        # Read for each recording, as the app does, so a change in Settings
        # counts from the next one.
        return RecordingOptions(
            frame_rate=frame_rate_for(config.load_recording_frame_rate(), rect),
            draw_cursor=config.load_recording_draw_cursor(),
            microphone=_microphone(audio),
        )

    @staticmethod
    def _finish(take: _Take) -> None:
        try:
            take.backend.stop()
        except RecordingPartsError as exc:
            remember(*(Path(part) for part in exc.parts))
            raise ToolError(
                f"The recording could not be joined into one file ({exc}). "
                f"Its pieces are kept: {', '.join(exc.parts)}."
            ) from exc
        except Exception as exc:  # noqa: BLE001 - boundary: any recorder's failure is reported
            tell(f"the recording of {take.area.name} failed to finish: {exc}")
            raise ToolError(
                f"The recording could not be finished: {exc}. "
                f"Whatever was written is at {take.path}."
            ) from exc


def _microphone(audio: str) -> str:
    """The microphone chosen in Snipux if it is still there, else the
    system's own: a recorder handed one that has gone does not start."""
    if AUDIO_MIC not in _PARTS[audio]:
        return ""
    chosen = load_recording_microphone()
    if chosen and any(each.id == chosen for each in microphones.list_microphones()):
        return chosen
    return ""


def _with_sound(source: str) -> str:
    if source == AUDIO_OFF:
        return " without sound"
    return " with " + " and ".join(_SOUND_NAMES[part] for part in _PARTS[source])


def _size(path: Path) -> str:
    try:
        size = path.stat().st_size
    except OSError:
        return " (the recorder left no file there)"
    return f" ({size / 1_000_000:.1f} MB)"
