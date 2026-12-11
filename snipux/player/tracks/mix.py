"""The ffmpeg graph that mixes a recording's separate tracks."""

from __future__ import annotations

from .model import Track


def mix_graph(tracks: list[Track], seek: float, reach: float) -> tuple[str, str] | None:
    """The graph and the label of its sound, for the tracks that are heard,
    or None where nothing is: whatever is cut or speeded then goes on from
    the label, as it would from the file's own `0:a`.

    ffmpeg has already moved to `seek` seconds into the file, and the sound
    is wanted for `reach` seconds after that: a track's times, which are
    the recording's, are counted from there."""
    heard = [track for track in tracks if track.heard]
    if not heard:
        return None
    chains = [_chain(track, seek, reach, number) for number, track in enumerate(heard)]
    labels = "".join(f"[m{number}]" for number in range(len(heard)))
    mixed = ";".join(chains)
    if len(heard) == 1:
        return mixed.replace("[m0]", "[mixed]"), "[mixed]"
    # amix divides by the number of inputs; put that back, so two tracks
    # are as loud mixed as alone.
    return (
        f"{mixed};{labels}amix=inputs={len(heard)}:duration=longest"
        f":dropout_transition=0,volume={len(heard)}[mixed]",
        "[mixed]",
    )


def _chain(track: Track, seek: float, reach: float, number: int) -> str:
    steps = [f"[0:a:{track.stream}]aresample=async=1:first_pts=0"]
    if not track.linked:
        # Its audio at time t is the file's at t - shift, and the stream
        # has begun at `seek`: what is heard starts where its clip does, or
        # at the start, and is put back to that time.
        heard_from = max(track.start - seek, 0.0)
        begin = heard_from - track.shift
        if begin < 0:
            # Its audio is later than the start of the stream: it is
            # silence until then, and that is the delay.
            heard_from, begin = heard_from - begin, 0.0
        end = track.end - seek - track.shift
        steps.append(f"atrim={begin:.4f}:{max(end, begin):.4f},asetpts=PTS-STARTPTS")
        milliseconds = round(heard_from * 1000)
        if milliseconds > 0:
            steps.append(f"adelay={milliseconds}|{milliseconds}")
        steps.append(f"apad=whole_dur={reach:.4f}")
        if track.volume != 100:
            steps.append(f"volume={track.volume / 100:.2f}")
    return ",".join(steps) + f"[m{number}]"
