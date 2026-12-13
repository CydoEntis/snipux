"""What the user is told about one of a recording's sounds that was lost.

Said by every recorder that records a sound beside the picture -- GNOME's
and Windows' -- so a lost microphone reads the same on both.
"""

from __future__ import annotations

from snipux.i18n import tr

from .options import AUDIO_MIC


def none_of(source: str) -> str:
    """`source` ("system" or "mic") was not heard at all."""
    if source == AUDIO_MIC:
        return tr("The microphone could not be recorded. The video is not affected.")
    return tr("The computer's sound could not be recorded. The video is not affected.")


def some_of(source: str) -> str:
    """Part of `source` was not heard."""
    if source == AUDIO_MIC:
        return tr(
            "Some of the microphone's sound could not be recorded. The video is not affected."
        )
    return tr(
        "Some of the computer's sound could not be recorded. The video is not affected."
    )


def not_apart() -> str:
    """Both were recorded, mixed, but not also each on a track of its own."""
    return tr(
        "The microphone and the computer's sound could not be saved as separate "
        "tracks, so the recording has them mixed."
    )


def not_added() -> str:
    """The sound was recorded but could not be put into the video."""
    return tr(
        "The sound could not be put into the recording, so it has none. "
        "The video is not affected."
    )
