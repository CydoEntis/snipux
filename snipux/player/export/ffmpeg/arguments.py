"""An export as ffmpeg's command line."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QRect

from ...closeups.filter import view_filter
from ...closeups.path import ViewPath
from ..systemffmpeg import constant_rate_flag, graph_file_flag, h264_encoder
from .cuts import SeekedCuts
from .ink import InkLayer, ink_graph

# Windows takes 32,767 characters of command line, all told.
LONGEST_GRAPH = 8000

# MP4's picture, by the H.264 encoder there is (`systemffmpeg.h264_encoder`).
_H264 = {
    "libx264": ("-c:v", "libx264", "-preset", "veryfast"),
    # The LGPL ffmpeg snipux's downloads carry has only this one. It has no
    # CRF; held between these quantisers it aims at about what x264's 20
    # does, and keeps its quality on a still screen instead of a bitrate.
    "libopenh264": ("-c:v", "libopenh264", "-rc_mode", "quality"),
}
# How much of the picture is kept, by the encoder and by what Settings says.
_KEPT = {
    "libx264": {
        "best": ("-crf", "15"), "balanced": ("-crf", "20"), "small": ("-crf", "27"),
    },
    "libopenh264": {
        "best": ("-qmin", "10", "-qmax", "18"), "balanced": ("-qmin", "18", "-qmax", "24"),
        "small": ("-qmin", "26", "-qmax", "34"),
    },
    "libvpx-vp9": {
        "best": ("-crf", "24"), "balanced": ("-crf", "32"), "small": ("-crf", "40"),
    },
}


@dataclass(frozen=True)
class _Encoding:
    """What a format is written with, and what its picture is put through."""

    video: tuple[str, ...]
    sound: tuple[str, ...]
    filters: str = ""


_ENCODINGS = {
    "mp4": _Encoding(
        # After the encoder (`_H264`): yuv420p rather than whatever the
        # source was, as it is the only chroma layout every browser and
        # phone decodes.
        video=("-pix_fmt", "yuv420p", "-movflags", "+faststart"),
        sound=("-c:a", "aac", "-b:a", "128k"),
        # H.264 in yuv420p cannot encode an odd width or height, and
        # a snip is whatever rectangle was dragged -- the first real
        # recording tried here was 983x680 and libx264 refused it
        # outright. Rounding DOWN to even loses at most one row or
        # column of pixels; rounding up would invent one.
        filters="scale=trunc(iw/2)*2:trunc(ih/2)*2",
    ),
    "webm": _Encoding(
        video=(
            "-c:v", "libvpx-vp9", "-b:v", "0",
            # VP9 is slow by default; `good`/4 is the usual
            # sane-quality-in-finite-time pairing for a short clip.
            "-row-mt", "1", "-deadline", "good", "-cpu-used", "4",
        ),
        sound=("-c:a", "libopus", "-b:a", "128k"),
    ),
    "gif": _Encoding(
        video=("-loop", "0"),
        sound=("-an",),
        # Two passes in one command: a palette generated from this clip
        # beats the fixed 216-colour web palette by a wide margin, and a
        # screen recording is mostly flat colour where the difference is
        # most visible. 15fps and 640px wide because the menu's own note
        # says GIF is big above ten seconds and this is where that is
        # kept honest.
        # Never wider than the clip: a small snip blown up to 640 was
        # both bigger and blurrier than what was recorded.
        filters=(
            "fps=15,scale='min(640,iw)':-1:flags=lanczos,split[a][b];"
            "[a]palettegen=stats_mode=diff[p];"
            "[b][p]paletteuse=dither=bayer:bayer_scale=5"
        ),
    ),
}


@dataclass(frozen=True)
class FfmpegCommand:
    source: Path
    part: Path
    format: str
    binary: str
    fps: float
    muted: bool
    cuts: SeekedCuts
    # Whether there is a track to cut up: one that is not there cannot be
    # named to a filter.
    has_sound: bool
    # The picture as it is, where that is all there is to write.
    copies_video: bool
    crop: QRect | None = None
    layers: list[InkLayer] = field(default_factory=list)
    # Which part of that is on screen when, where it is not always all of it.
    views: ViewPath | None = None
    # Where a graph too long for a command line is written.
    graph_file: Path | None = None
    # The layers' pictures, in order, once they are files.
    ink_files: list[Path] = field(default_factory=list)
    # The recording's separate tracks as one sound, and the label it ends
    # on, where they have been edited: ahead of anything cut or speeded.
    mix: tuple[str, str] | None = None
    quality: str = "balanced"

    def arguments(self) -> list[str]:
        if self.format == "m4a":
            return self._sound_only_arguments()
        if self.copies_video:
            return self._copy_arguments()
        if self.format not in _ENCODINGS:
            raise ValueError(f"ffmpeg does not handle {self.format!r} here")
        return [
            *self._input_arguments(),
            *self._encoding_arguments(),
            *self._filter_arguments(),
            *self._rate_arguments(),
            "-progress", "pipe:1", "-nostats", str(self.part),
        ]

    def _sound_only_arguments(self) -> list[str]:
        """The sound of what is kept, with no picture."""
        args = [*self._input_arguments(), "-vn"]
        if self.mix is not None or self.cuts.changes_time:
            graph, label = self._sound_graph()
            args += ["-filter_complex", graph, "-map", label]
        else:
            args += ["-map", "0:a"]
        return [*args, "-c:a", "aac", "-b:a", "160k",
                "-progress", "pipe:1", "-nostats", str(self.part)]

    def _copy_arguments(self) -> list[str]:
        """The whole source with its video stream untouched: no seek, no
        filter and no frame rate, none of which a copied stream can take.
        Seconds instead of the clip's own length, and no generation lost.
        """
        args = ["-hide_banner", "-nostdin", "-y", "-i", str(self.source),
                "-c:v", "copy"]
        args += ["-an"] if self.muted else ["-c:a", "copy"]
        if self.format == "mp4":
            args += ["-movflags", "+faststart"]
        return args + ["-progress", "pipe:1", "-nostats", str(self.part)]

    def _input_arguments(self) -> list[str]:
        # `-ss` before `-i` seeks by keyframe, which is fast; the re-encode
        # that follows is what makes the cut land on the exact frame, so
        # there is no accuracy to trade away here.
        args = ["-hide_banner", "-nostdin", "-y",
                "-ss", f"{self.cuts.seek:.3f}", "-i", str(self.source)]
        # Before any option of the output's: what follows one input and is
        # ahead of another is read as the second one's.
        for path in self.ink_files:
            args += ["-i", str(path)]
        return args + ["-t", f"{self.cuts.duration:.3f}"]

    def _encoding_arguments(self) -> list[str]:
        encoding = _ENCODINGS[self.format]
        codec = ()
        if self.format == "mp4":
            encoder = h264_encoder(self.binary)
            codec = (*_H264[encoder], *_KEPT[encoder][self.quality])
        elif self.format == "webm":
            codec = _KEPT["libvpx-vp9"][self.quality]
        return [*codec, *encoding.video, *(("-an",) if self.muted else encoding.sound)]

    def _rate_arguments(self) -> list[str]:
        if self.format == "gif":
            return []           # set inside the filter graph
        return [constant_rate_flag(self.binary), "cfr", "-r", f"{self.fps:g}"]

    def _filter_arguments(self) -> list[str]:
        filters = self._picture_filters()
        if self.layers or self.cuts.changes_time or self.views or self.mix:
            return self._graph_arguments(filters)
        return ["-vf", ",".join(filters)] if filters else []

    def _picture_filters(self) -> list[str]:
        """What every frame is put through once the ink is on it and the
        frames left out are gone, in order."""
        filters = []
        if self.crop is not None:
            # Exactly: rounded to what the colour is kept for, as a crop is
            # otherwise, it would not be the part that was chosen.
            at = self.crop
            filters.append(
                f"crop={at.width()}:{at.height()}:{at.x()}:{at.y()}:exact=1"
            )
        if self.views is not None:
            filters.append(view_filter(self.views, self.fps))
        if _ENCODINGS[self.format].filters:
            filters.append(_ENCODINGS[self.format].filters)
        if self.layers and self.format != "gif":
            # Back out of the ink's RGB for the encoder to choose from what
            # it can take: VP9 would keep it, in a profile browsers refuse.
            filters.append("format=yuv420p")
        return filters

    def _graph_arguments(self, filters: list[str]) -> list[str]:
        graph, sound = self._graph(filters)
        if self.graph_file is not None and len(graph) > LONGEST_GRAPH:
            self.graph_file.write_text(graph, encoding="utf-8")
            args = [graph_file_flag(self.binary), str(self.graph_file)]
        else:
            args = ["-filter_complex", graph]
        args += ["-map", "[out]"]
        if not self.cuts.changes_time or self.has_sound:
            args += ["-map", sound]
        return args

    def _graph(self, filters: list[str]) -> tuple[str, str]:
        """It, and the label of its sound."""
        graph, picture = "", "[0:v]"
        if self.layers:
            ink, picture = ink_graph(self.layers, self.cuts.seek)
            graph = f"{ink};"
        retimed = self.cuts.changes_time
        steps = [self.cuts.picture_filter(), *filters] if retimed else filters
        graph += f"{picture}{','.join(steps)}[out]"
        if not self.has_sound:
            return graph, "0:a?"
        if not retimed and self.mix is None:
            return graph, "0:a?"
        sound, label = self._sound_graph()
        return f"{graph};{sound}", label

    def _sound_graph(self) -> tuple[str, str]:
        """The sound that is kept and the label it ends on: the mix of the
        tracks, where there is one, put through what is cut or speeded."""
        mixed = self.mix[0] if self.mix else ""
        source = self.mix[1] if self.mix else "[0:a]"
        if not self.cuts.changes_time:
            return mixed, source
        graph = self.cuts.sound_filter(source) + "[sound]"
        return (f"{mixed};{graph}" if mixed else graph), "[sound]"
