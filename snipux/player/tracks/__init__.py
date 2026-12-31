"""The recording's sound as separate tracks: which a file has, what has been
done to each, and what an export makes of them.

A recording made with the microphone and the computer's sound both on holds
three audio tracks (`SPLIT_LAYOUT`): the two mixed, which is what any player
plays, then each alone. While every track is linked the edit leaves the mix
as it is; splitting one off is what makes the export rebuild the sound from
the separate tracks.
"""

from .model import SPLIT_LAYOUT, SoundTracks, Track, whole_sound
from .probe import audio_track_count

__all__ = ["SPLIT_LAYOUT", "SoundTracks", "Track", "audio_track_count", "whole_sound"]
