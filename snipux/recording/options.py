"""What a recording is asked to record: its sound, its frame rate, its cursor."""

from __future__ import annotations

from dataclasses import dataclass

# The recording bar's audio choices, by the identifiers
# `design.tokens.AUDIO_SOURCES` gives them. Named here too because this is
# the module that has to act on them, and it must not import the design
# package to find out what "mic" means.
AUDIO_OFF = "off"
AUDIO_MIC = "mic"
AUDIO_SYSTEM = "system"
# The microphone and the computer's sound in one track, only where a
# backend says `mixes_sound`.
AUDIO_BOTH = "both"


@dataclass(frozen=True)
class RecordingOptions:
    """The choices a recorder acts on.

    Handed in by whoever starts the recording rather than read here: this
    module is a backend, and `config.json` belongs to `setup_desktop`,
    which a backend has no business importing. The defaults are the
    Settings window's own -- `tokens.RECORDING_FRAME_RATE_DEFAULT`, cursor
    drawn -- repeated because this module does not import the design
    package either.
    """

    frame_rate: int = 30
    draw_cursor: bool = True
    # The input device's id, as `platform.microphones` lists it, or "" for
    # the system's default.
    microphone: str = ""
    # What an instant replay asks of a recorder that takes them
    # (`RecordingBackend.takes_size_and_bitrate`): the video's size in pixels
    # and its bitrate. A normal recording leaves both unset, and is made
    # exactly as it always was.
    video_size: tuple[int, int] | None = None
    video_bitrate_kbps: int = 0
