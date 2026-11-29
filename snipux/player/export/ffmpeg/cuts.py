"""What is kept of the source, in the time ffmpeg has after its seek."""

from __future__ import annotations

from dataclasses import dataclass

from ...trim import TrimState


@dataclass(frozen=True)
class SeekedCuts:
    """`gaps` are what is left out, and `reach` is how far the last of what
    is kept goes: both the source's time, from `seek` on. `duration` is how
    much is kept."""

    seek: float
    reach: float
    gaps: list[tuple[float, float]]
    duration: float

    @classmethod
    def of(cls, state: TrimState, fps: float) -> SeekedCuts:
        # Cut between frames: a little before the ones the range starts and
        # ends on. Both are times rounded on their way here, and a cut a
        # hair past a frame's own time leaves that frame out. Just under
        # half a frame, because at half the constant-rate output cannot say
        # which slot the first frame goes in, and fills two with it.
        before = 0.4 / fps
        start, end = state.span
        seek = max(0.0, start - before)
        end = end if end >= state.duration - before else end - before
        gaps = [
            (first - before - seek, last - before - seek) for first, last in state.gaps
        ]
        reach = end - seek
        kept = reach - sum(last - first for first, last in gaps)
        return cls(seek, reach, gaps, max(0.05, kept))

    def picture_filter(self) -> str:
        """The frames in no gap, each moved up by the gaps before it."""
        inside = "+".join(f"gte(t,{a:.4f})*lt(t,{b:.4f})" for a, b in self.gaps)
        passed = "+".join(f"gte(T,{b:.4f})*{b - a:.4f}" for a, b in self.gaps)
        return f"select='not({inside})',setpts='PTS-({passed})/TB'"

    def sound_filter(self) -> str:
        """The sound between the same times, end to end. Made gapless first,
        for what is joined is counted in samples from here on."""
        starts = [0.0, *(b for _a, b in self.gaps)]
        ends = [*(a for a, _b in self.gaps), self.reach]
        count = len(starts)
        steps = [
            "[0:a]aresample=async=1:first_pts=0,asplit="
            + str(count) + "".join(f"[s{n}]" for n in range(count))
        ]
        steps += [
            f"[s{n}]atrim={a:.4f}:{b:.4f},asetpts=PTS-STARTPTS[t{n}]"
            for n, (a, b) in enumerate(zip(starts, ends))
        ]
        pieces = "".join(f"[t{n}]" for n in range(count))
        return ";".join(steps) + f";{pieces}concat=n={count}:v=0:a=1"
