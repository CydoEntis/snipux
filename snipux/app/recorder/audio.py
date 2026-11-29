"""Which sound a recording carries."""

from __future__ import annotations

from snipux import design, platform, setup_desktop


class AudioChoice:
    """Remembered, across recordings and restarts: see
    `setup_desktop.load_recording_audio`."""

    def __init__(self):
        self.source = setup_desktop.load_recording_audio()

    def choose(self, source: str) -> None:
        self.source = source
        setup_desktop.save_recording_audio(source)

    def drop_if_unavailable(self) -> None:
        """So what the bar says and what gets recorded agree: a source this
        machine can no longer offer shows as what will really happen."""
        self.source = self.recordable()

    def recordable(self) -> str:
        """A source the bar greyed can still be the remembered choice if the
        microphone went away after it was picked; record without sound
        rather than fail the whole recording over it."""
        if platform.current.audio_source_unavailable_reason(self.source):
            return design.tokens.AUDIO_DEFAULT
        return self.source
