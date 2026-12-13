"""The sound of a fast recording: heard by snipux, as the Qt recorder's is,
and written to files for `mux.py` to put in the video once it has stopped.

ffmpeg on Windows has no way to hear the computer's own sound (it would
need a virtual device), so the WASAPI loopback and microphone listeners of
`windows/sound/` are used as they are. The tracks are the editor's split
layout (`player.tracks.SPLIT_LAYOUT`): the mix first, then, with both
sounds, the computer alone and the microphone alone.
"""

from __future__ import annotations

from collections.abc import Callable

from snipux import platform

from ...options import AUDIO_BOTH, AUDIO_MIC, AUDIO_OFF, AUDIO_SYSTEM
from ..sound import SystemSound


def sound_for(
    audio_source: str,
    microphone: str,
    writer: Callable[[str], object],
    system_sound=SystemSound,
):
    """(`SystemSound`, its tracks' writers in order), or (None, []) for no
    sound. `writer(name)` makes where a track called `name` -- "mix",
    "system" or "mic" -- is written."""
    if audio_source == AUDIO_OFF:
        return None, []

    def open_microphone():
        return platform.current.open_microphone(microphone)

    mix = writer("mix")
    if audio_source == AUDIO_SYSTEM:
        return system_sound(mix_into=mix), [mix]
    if audio_source == AUDIO_MIC:
        return system_sound(open_microphone, mix_into=mix, source=AUDIO_MIC), [mix]
    if audio_source != AUDIO_BOTH:
        raise RuntimeError(f"cannot record {audio_source!r} sound on Windows")
    apart = (writer("system"), writer("mic"))
    sound = system_sound(open_microphone=open_microphone, apart=apart, mix_into=mix)
    return sound, [mix, *apart]
