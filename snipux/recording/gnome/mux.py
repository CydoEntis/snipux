"""The ffmpeg arguments that put one piece's sound on its video."""

from __future__ import annotations

from .pulse_audio import PulseAudioCapture

_SILENCE = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
_OPUS = ["-c:a", "libopus", "-b:a", "128k"]


def sound_arguments(
    video: str,
    started_at: float,
    captures: list[PulseAudioCapture | None],
    length: float,
    output: str,
) -> list[str]:
    """`video`, which began at `started_at`, with a sound for each of the
    recording's sources, in order: a capture, or None where this piece has
    none of that source. One source is one track; two are three -- the two
    mixed, then each alone, `player.tracks.SPLIT_LAYOUT`'s order -- so any
    player plays the mix and the editor can take them apart.
    """
    if len(captures) == 2:
        return _split_arguments(video, started_at, captures, length, output)
    (capture,) = captures
    if capture is None:
        return _silence_arguments(video, length, output)
    return _mux_arguments(video, started_at, capture, length, output)


def _silence_arguments(video: str, length: float, output: str) -> list[str]:
    """The video as it is, with silence for its sound. The join copies
    streams, and takes which ones there are from the first piece: one
    piece without a track among others that have one lost the sound of
    all of them, or the join."""
    return [
        "-i", video, *_SILENCE,
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
        *_OPUS, "-t", f"{length:.3f}", output,
    ]


def _mux_arguments(
    video: str, started_at: float, capture: PulseAudioCapture, length: float, output: str
) -> list[str]:
    """The video as it is, with its sound lined up: trimmed by however
    long it ran before the video started, or delayed by however long it
    started after, and cut at the video's own `length` -- the sound
    stops after the video does.
    """
    lead = started_at - capture.started_at()
    audio_input = (
        ["-ss", f"{lead:.3f}"] if lead >= 0 else ["-itsoffset", f"{-lead:.3f}"]
    )
    return [
        "-i", video, *audio_input, "-i", capture.path,
        "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-t", f"{length:.3f}", output,
    ]


def _split_arguments(
    video: str,
    started_at: float,
    captures: list[PulseAudioCapture | None],
    length: float,
    output: str,
) -> list[str]:
    """The video as it is, with the two sounds mixed and then each alone.

    Mixing re-encodes, so each sound is lined up inside the graph rather
    than by `-itsoffset`, which amix would not honour: trimmed by `-ss`, or
    delayed by `adelay`. Each is padded, so a capture that ended early is
    silence to the end rather than a shorter track, and `-t` cuts them all
    at the video's length.
    """
    inputs: list[str] = ["-i", video]
    chains = []
    for number, capture in enumerate(captures, 1):
        delay = 0.0
        if capture is None:
            inputs += _SILENCE
        else:
            lead = started_at - capture.started_at()
            inputs += ["-ss", f"{max(lead, 0.0):.3f}", "-i", capture.path]
            delay = max(-lead, 0.0)
        chains.append(_lined_up(number, delay))
    # amix divides by its inputs; put that back, as the editor's own mix
    # does (`player.tracks.mix`), so the mix is as loud as the two alone.
    mix = "[a1][a2]amix=inputs=2:duration=longest:dropout_transition=0,volume=2[mix]"
    return [
        *inputs, "-filter_complex", ";".join([*chains, mix]),
        "-map", "0:v:0", "-map", "[mix]", "-map", "[b1]", "-map", "[b2]",
        "-c:v", "copy", *_OPUS, "-t", f"{length:.3f}", output,
    ]


def _lined_up(number: int, delay: float) -> str:
    """Input `number`'s sound as stereo, `delay` seconds late, padded with
    silence, and split in two: one for the mix and one alone. A microphone
    is often mono, and amix takes one layout."""
    steps = ["aformat=sample_rates=48000:channel_layouts=stereo"]
    milliseconds = round(delay * 1000)
    if milliseconds > 0:
        steps.append(f"adelay={milliseconds}|{milliseconds}")
    steps += ["apad", "asplit"]
    return f"[{number}:a]{','.join(steps)}[a{number}][b{number}]"
