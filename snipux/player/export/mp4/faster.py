"""The sound of an MP4 export without ffmpeg: what is kept of it, and that
of a stretch played faster or slower. Slowed, each grain is written twice.

With no tempo filter to hand, a stretch at 4x keeps one grain of sound in
every four, each faded in and out over a few milliseconds so the joins do
not click. The pitch stays where it was, which is what keeps a voice at 2x
sounding like the person; the joins are a slight flutter, which is no more
than anyone expects of sound played that fast. Only the faded edges are
touched sample by sample -- the rest is sliced as bytes.
"""

from __future__ import annotations

from array import array

from ...speed import Piece

# In frames of sound at 48 kHz: 30 ms grains, faded over 3 ms at each end.
GRAIN = 1440
FADE = 144


def kept_sound(chunk: bytes, at: int, pieces: list[Piece], channels: int) -> bytes:
    """What is written of `chunk` of 16-bit sound, whose first frame is frame
    `at` of the range: only what `pieces` keep, and of a faster piece only
    its grains. `pieces` are in frames of the range, too."""
    frame_bytes = 2 * channels
    frames = len(chunk) // frame_bytes
    kept = bytearray()
    for start, end, times in pieces:
        first, last = max(start, at), min(end, at + frames)
        if last <= first:
            continue
        part = chunk[(first - at) * frame_bytes:(last - at) * frame_bytes]
        kept += part if times == 1 else grains(part, first - start, times, channels)
    return bytes(kept)


def grains(part: bytes, into: int, times: float, channels: int) -> bytes:
    """The grains `part` has of a piece `times` as fast, whose frame `into`
    it starts on: every `times`th, counted from the piece's start, or under
    1 each of them over again."""
    copies = round(1 / times) if times < 1 else 1
    frame_bytes = 2 * channels
    frames = len(part) // frame_bytes
    kept, at = bytearray(), 0
    while at < frames:
        grain, inside = divmod(into + at, GRAIN)
        upto = min(frames, at + GRAIN - inside)
        if times < 1 or grain % times == 0:
            kept += _faded(part[at * frame_bytes:upto * frame_bytes], inside, channels) * copies
        at = upto
    return bytes(kept)


def _faded(grain: bytes, inside: int, channels: int) -> bytes:
    """`grain`, which starts `inside` frames into a whole one, with its
    first and last `FADE` frames of that whole ramped."""
    samples = array("h", grain)
    frames = len(samples) // channels
    edges = [
        *range(0, min(frames, FADE - inside)),
        *range(max(0, GRAIN - FADE - inside), frames),
    ]
    for frame in edges:
        place = inside + frame
        gain = min(place, GRAIN - 1 - place) / FADE
        for index in range(frame * channels, (frame + 1) * channels):
            samples[index] = int(samples[index] * gain)
    return samples.tobytes()
