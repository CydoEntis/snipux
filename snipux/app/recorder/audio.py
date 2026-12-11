"""Which sound a recording carries."""

from __future__ import annotations

from typing import Callable

from snipux import design, platform, setup_desktop
from snipux.config.recording import load_recording_microphone, save_recording_microphone
from snipux.platform import microphones
from snipux.recording import AUDIO_BOTH, AUDIO_MIC, AUDIO_OFF, AUDIO_SYSTEM

# Which of the two toggles each stored source has on.
_PARTS = {
    AUDIO_OFF: (),
    AUDIO_MIC: (AUDIO_MIC,),
    AUDIO_SYSTEM: (AUDIO_SYSTEM,),
    AUDIO_BOTH: (AUDIO_MIC, AUDIO_SYSTEM),
}


class AudioChoice:
    """Remembered, across recordings and restarts: see
    `setup_desktop.load_recording_audio`. `mixes_sound` says whether the
    recorder can take the microphone and the computer's sound at once."""

    def __init__(self, mixes_sound: Callable[[], bool] = lambda: False):
        self.source = setup_desktop.load_recording_audio()
        self._mixes_sound = mixes_sound

    @property
    def microphone(self) -> str:
        """The chosen input device's id, or "" for the system's default."""
        return load_recording_microphone()

    def has(self, part: str) -> bool:
        return part in _PARTS.get(self.source, ())

    def choose(self, source: str) -> None:
        self.source = source
        setup_desktop.save_recording_audio(source)

    def choose_microphone(self, device_id: str) -> None:
        """Choosing one is asking to hear it."""
        save_recording_microphone(device_id)
        if not self.has(AUDIO_MIC):
            self.toggle(AUDIO_MIC)

    def toggle(self, part: str) -> None:
        """Switch the microphone or the computer's sound. Where only one
        can be recorded, turning one on turns the other off."""
        parts = set(_PARTS.get(self.source, ())) ^ {part}
        if len(parts) == 2 and not self._mixes_sound():
            parts = {part}
        self.choose(_source_of(parts))

    def drop_if_unavailable(self) -> None:
        """So what the rail says and what gets recorded agree: a source this
        machine can no longer offer shows as what will really happen."""
        self.source = self.recordable()

    def recordable(self) -> str:
        """A source the rail greyed can still be the remembered choice if the
        microphone went away after it was picked; record without it rather
        than fail the whole recording over it."""
        parts = {
            part for part in _PARTS.get(self.source, ())
            if not platform.current.audio_source_unavailable_reason(part)
        }
        if len(parts) == 2 and not self._mixes_sound():
            parts = {AUDIO_MIC}
        return _source_of(parts)

    def recordable_microphone(self) -> str:
        """The chosen device if it is still there, else the default: a
        recorder handed one that has gone does not start at all."""
        chosen = self.microphone
        if not chosen or AUDIO_MIC not in _PARTS.get(self.recordable(), ()):
            return ""
        found = any(each.id == chosen for each in microphones.list_microphones())
        return chosen if found else ""


def _source_of(parts: set[str]) -> str:
    for source, wanted in _PARTS.items():
        if parts == set(wanted):
            return source
    return design.tokens.AUDIO_DEFAULT
