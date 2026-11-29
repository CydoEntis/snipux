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


@dataclass(frozen=True)
class RecordingOptions:
    """The two Settings choices a recorder acts on.

    Handed in by whoever starts the recording rather than read here: this
    module is a backend, and `config.json` belongs to `setup_desktop`,
    which a backend has no business importing. The defaults are the
    Settings window's own -- `tokens.RECORDING_FRAME_RATE_DEFAULT`, cursor
    drawn -- repeated because this module does not import the design
    package either.
    """

    frame_rate: int = 30
    draw_cursor: bool = True
