"""What is kept of the source, in the time ffmpeg has after its seek."""

from __future__ import annotations

from dataclasses import dataclass

from ... import speed
from ...trim import TrimState


@dataclass(frozen=True)
class SeekedCuts:
    """`gaps` are what is left out, `reach` is how far the last of what is
    kept goes, and `pieces` are what is kept, split where its speed changes:
    all the source's time, from `seek` on. `duration` is how long what is
    written lasts, which is output time."""

    seek: float
    reach: float
    gaps: list[tuple[float, float]]
    duration: float
    pieces: list[speed.Piece]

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

        def seeked(edge: float) -> float:
            return edge - before - seek

        gaps = [(seeked(first), seeked(last)) for first, last in state.gaps]
        reach = end - seek
        edges = [0.0, *(edge for gap in gaps for edge in gap), reach]
        stretches = [
            speed.Stretch(seeked(each.start), seeked(each.end), each.times)
            for each in state.stretches
        ]
        pieces = speed.paced(list(zip(edges[::2], edges[1::2])), stretches)
        return cls(seek, reach, gaps, max(0.05, speed.output_length(pieces)), pieces)

    @property
    def is_retimed(self) -> bool:
        return any(times != 1 for _start, _end, times in self.pieces)

    @property
    def changes_time(self) -> bool:
        """Whether a frame's time in what is written is not its time here:
        something is left out of the middle, or played faster."""
        return bool(self.gaps) or self.is_retimed

    def picture_filter(self) -> str:
        """The frames in no gap, each moved to its time in what is written."""
        steps = []
        if self.gaps:
            inside = "+".join(f"gte(t,{a:.4f})*lt(t,{b:.4f})" for a, b in self.gaps)
            steps.append(f"select='not({inside})'")
        steps.append(self._retimed_pts() if self.is_retimed else self._moved_up_pts())
        return ",".join(steps)

    def _moved_up_pts(self) -> str:
        """Each moved up by the gaps before it."""
        passed = "+".join(f"gte(T,{b:.4f})*{b - a:.4f}" for a, b in self.gaps)
        return f"setpts='PTS-({passed})/TB'"

    def _retimed_pts(self) -> str:
        """Each at where its piece starts in what is written, plus how far
        into the piece it is over how many times faster the piece goes. The
        output's constant rate then drops the frames that fall in the same
        slot, which is what leaves three in four out of a stretch at 4x.
        Whatever frame is in no piece is in a gap, and selected out."""
        terms, written = [], 0.0
        starts = [start for start, _end, _times in self.pieces]
        for number, (start, end, times) in enumerate(self.pieces):
            within = []
            if number:
                within.append(f"gte(T,{start:.4f})")
            if number + 1 < len(starts):
                within.append(f"lt(T,{starts[number + 1]:.4f})")
            terms.append("*".join([*within, f"({written:.4f}+(T-{start:.4f})/{times})"]))
            written += (end - start) / times
        return f"setpts='({'+'.join(terms)})/TB'"

    def sound_filter(self, source: str = "[0:a]") -> str:
        """The sound of each piece, at its speed, end to end. Made gapless
        first, for what is joined is counted in samples from here on.
        `source` is where the sound comes from: the file's own, or a mix."""
        count = len(self.pieces)
        steps = [
            f"{source}aresample=async=1:first_pts=0,asplit="
            + str(count) + "".join(f"[s{n}]" for n in range(count))
        ]
        steps += [
            f"[s{n}]atrim={a:.4f}:{b:.4f},asetpts=PTS-STARTPTS{_tempo(times)}[t{n}]"
            for n, (a, b, times) in enumerate(self.pieces)
        ]
        pieces = "".join(f"[t{n}]" for n in range(count))
        return ";".join(steps) + f";{pieces}concat=n={count}:v=0:a=1"


def _tempo(times: float) -> str:
    """`atempo` as many times over as it takes: one goes to 2x at most, and
    a chain of them keeps the pitch where one resample would not."""
    if times < 1:
        return f",atempo={times:.1f}"
    filters, left = "", times
    while left > 1:
        step = min(2, left)
        filters += f",atempo={step:.1f}"
        left /= step
    return filters
