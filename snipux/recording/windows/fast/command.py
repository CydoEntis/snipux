"""The ffmpeg command lines of the fast recorder, built and nothing else.

Every flag here is in ffmpeg's own documentation or source, checked against
master in December 2026; `docs/design/fast-windows-recorder.md` lists them
and says which were never run on a real card:

* `ddagrab` (ffmpeg 6.0 and later): `output_idx`, `framerate`, `draw_mouse`,
  `video_size`, `offset_x`, `offset_y`. Its frames carry wall-clock times
  from the first one, and it repeats the last frame when the screen is still
  (`dup_frames`, on by default), so a recording is as long as it ran.
* `scale_d3d11` (ffmpeg 8.0 and later), only where a replay asks for a
  smaller size and the probe found it -- it scales on the card.
* `-progress FILE -stats_period 0.1`: key=value blocks, `out_time_us` among
  them, written however `-nostats` is set; what says the recording began
  and how long the video came out.
* No `-nostdin`: `q` on stdin is how it is stopped with its file finished.
"""

from __future__ import annotations

from dataclasses import dataclass

from .area import Area
from .encoders import Encoder

# How often ffmpeg writes its progress, in seconds.
_PROGRESS_SECONDS = "0.1"


@dataclass(frozen=True)
class Grab:
    """What one ffmpeg is asked to grab and how."""

    area: Area
    frame_rate: int
    cursor: bool
    # An instant replay's size in pixels, where the card can scale to it.
    size: tuple[int, int] | None = None
    video_kbps: int = 0
    # How often a keyframe comes: somewhere for a replay's pieces to be cut,
    # and for the editor to seek to.
    keyframe_seconds: int = 2


def graph(grab: Grab, encoder: Encoder) -> str:
    """The `-filter_complex` graph: the grab, any scaling, then whatever the
    encoder needs."""
    area = grab.area
    source = [
        f"output_idx={area.output}",
        f"framerate={grab.frame_rate}",
        f"draw_mouse={1 if grab.cursor else 0}",
    ]
    if not area.whole:
        source += [
            f"video_size={area.width}x{area.height}",
            f"offset_x={area.x}",
            f"offset_y={area.y}",
        ]
    chain = ["ddagrab=" + ":".join(source)]
    if grab.size is not None and grab.size != (area.width, area.height):
        chain.append(f"scale_d3d11=width={grab.size[0]}:height={grab.size[1]}")
    return ",".join([*chain, *encoder.filters])


def _head(binary: str, progress: str) -> list[str]:
    return [
        binary, "-hide_banner", "-loglevel", "error", "-nostats", "-y",
        "-progress", progress, "-stats_period", _PROGRESS_SECONDS,
    ]


def _encode(grab: Grab, encoder: Encoder) -> list[str]:
    return [
        "-c:v", encoder.codec, *encoder.rate_arguments(grab.video_kbps),
        "-g", str(grab.frame_rate * grab.keyframe_seconds),
        "-fps_mode", "cfr", "-r", str(grab.frame_rate),
        "-an",
    ]


def record_command(
    binary: str, grab: Grab, encoder: Encoder, output: str, progress: str
) -> list[str]:
    """One piece of an ordinary recording, video only: the sound is put in
    when it stops (`mux.py`)."""
    return [
        *_head(binary, progress),
        "-filter_complex", graph(grab, encoder),
        *_encode(grab, encoder),
        output,
    ]


def ring_command(
    binary: str, grab: Grab, encoder: Encoder, pattern: str, listing: str,
    progress: str, segment_seconds: float,
) -> list[str]:
    """An instant replay's pieces, written one after another by ffmpeg's
    segment muxer: each a whole MP4 that starts at 0 and on a keyframe,
    each listed in the CSV `listing` -- name, start, end -- once finished."""
    return [
        *_head(binary, progress),
        "-filter_complex", graph(grab, encoder),
        *_encode(grab, encoder),
        "-f", "segment",
        "-segment_time", f"{segment_seconds:g}",
        "-segment_format", "mp4",
        "-reset_timestamps", "1",
        "-segment_list", listing,
        "-segment_list_type", "csv",
        pattern,
    ]


def trial_command(binary: str, encoder: Encoder) -> list[str]:
    """A handful of frames of the first monitor through `encoder`, thrown
    away: whether this card, this driver and this ffmpeg can do it at all."""
    grab = Grab(Area(0, 0, 0, 0, 0, whole=True), frame_rate=30, cursor=False)
    return [
        binary, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-filter_complex", graph(grab, encoder),
        "-frames:v", "5",
        "-c:v", encoder.codec, *encoder.rate_arguments(0),
        "-f", "null", "-",
    ]
