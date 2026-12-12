"""`trim_recording`, `cut_silence` and `export_recording`: what the recording
editor does to a recording, done without showing it. Each writes a new file
beside the one it was given."""

from __future__ import annotations

from pathlib import Path

from ..toolbox import Tool, ToolError, text_content
from . import arguments as read
from .cutting import FORMATS, Clip, Cutter
from .notes import tell
from .recent import SHOWN_WITH_OPEN_IN_EDITOR

_NAMES = {"mp4": "MP4", "webm": "WebM", "gif": "GIF", "m4a": "M4A"}
_NEW_FILE = (
    "Writes a new file beside the recording and never changes the recording itself; "
    f"replies with its path, length and size. {SHOWN_WITH_OPEN_IN_EDITOR}"
)


def _kept(clip: Clip, arguments: dict) -> None:
    """Keep from `start` to `end`, in seconds of the recording; either left
    out is its beginning or its end."""
    from snipux.design import tokens

    trim = clip.edit.trim
    length = trim.duration
    start = read.number(arguments, "start", 0.0)
    end = read.number(arguments, "end", length)
    if not 0 <= start < length:
        raise ToolError(f"'start' must be from 0 to under {length:.2f}, the recording's length.")
    # A hair past the end is the end: a length is rounded wherever it is read.
    if end > length + 0.05:
        raise ToolError(f"'end' is past the end of the recording, which is {length:.2f} s long.")
    end = min(end, length)
    if end - start < tokens.PlayerMetric.MIN_RANGE_S:
        raise ToolError(
            f"'end' must be at least {tokens.PlayerMetric.MIN_RANGE_S} s after 'start'."
        )
    trim.start, trim.end = start, end


def _said(clip: Clip, written: Path | None, format_id: str) -> str:
    if written is None:
        return (
            f"Nothing to write: {clip.edit.path} is already a whole {_NAMES[format_id]}. "
            "Use it as it is."
        )
    tell(f"wrote {written}")
    size = written.stat().st_size
    size_words = f"{size / 1_000_000:.1f} MB" if size >= 1_000_000 else f"{size // 1000} KB"
    return f"Wrote {written}: {clip.edit.trim.length:.1f} seconds, {size_words}."


def _as(clip: Clip, format_id: str) -> str:
    """What to add when a cut of a WebM is not one."""
    if clip.edit.path.suffix.lower() != ".webm" or format_id == "webm":
        return ""
    return " It is an MP4: this computer has no ffmpeg to write a WebM with."


def trim_recording(cutter: Cutter, arguments: dict) -> str:
    clip = cutter.open(read.existing_file(arguments, "path"))
    _kept(clip, arguments)
    format_id = cutter.own_format(clip)
    return _said(clip, cutter.write(clip, format_id), format_id) + _as(clip, format_id)


def cut_silence(cutter: Cutter, arguments: dict) -> str:
    clip = cutter.open(read.existing_file(arguments, "path"))
    cutter.cut_silence(clip)
    trim = clip.edit.trim
    if not trim.cuts:
        return f"No pause over 1.5 seconds was found in {clip.edit.path}; nothing was written."
    format_id = cutter.own_format(clip)
    written = cutter.write(clip, format_id)
    cut = (
        f"Cut {len(trim.cuts)} pause{'s' if len(trim.cuts) > 1 else ''}, "
        f"{trim.duration - trim.kept:.1f} seconds in all. "
    )
    return cut + _said(clip, written, format_id) + _as(clip, format_id)


def export_recording(cutter: Cutter, arguments: dict) -> str:
    path = read.existing_file(arguments, "path")
    format_id = read.choice(arguments, "format", "mp4", FORMATS)
    clip = cutter.open(path)
    _kept(clip, arguments)
    return _said(clip, cutter.write(clip, format_id), format_id)


_PATH = {"type": "string", "description": "The recording (.mp4, .webm, .mkv, .mov)."}
_START = {"type": "number", "minimum": 0, "description": "Keep from here, in seconds."}
_END = {"type": "number", "exclusiveMinimum": 0, "description": "Keep up to here, in seconds."}
_FORMAT = {
    "type": "string",
    "enum": list(FORMATS),
    "default": "mp4",
    "description": (
        "mp4 (plays everywhere), webm, gif (no sound; best kept short) or m4a (the "
        "sound alone). m4a always needs ffmpeg on this computer, and so does a webm "
        "that has to be encoded; without it the reply says so."
    ),
}


def _schema(properties: dict, required: list[str]) -> dict:
    return {
        "type": "object", "properties": properties, "required": required,
        "additionalProperties": False,
    }


def clip_tools(cutter: Cutter) -> list[Tool]:
    return [
        Tool(
            "trim_recording",
            "Keep only part of a recording, from 'start' to 'end' in seconds, as "
            f"Snipux's recording editor trims one. {_NEW_FILE}",
            _schema({"path": _PATH, "start": _START, "end": _END}, ["path", "start", "end"]),
            lambda arguments: [text_content(trim_recording(cutter, arguments))],
        ),
        Tool(
            "cut_silence",
            "Cut the pauses out of a recording, as the recording editor's Cut silence "
            "does: every quiet stretch over 1.5 seconds, judged against the recording's "
            "own loudness, keeping a quarter of a second either side so no word is "
            f"clipped. Needs a recording with sound. {_NEW_FILE}",
            _schema({"path": _PATH}, ["path"]),
            lambda arguments: [text_content(cut_silence(cutter, arguments))],
        ),
        Tool(
            "export_recording",
            "Write a recording as another format -- mp4, webm, gif, or m4a for the "
            "sound alone -- optionally keeping only 'start' to 'end' in seconds, as the "
            f"recording editor's Export does. {_NEW_FILE}",
            _schema(
                {"path": _PATH, "format": _FORMAT, "start": _START, "end": _END},
                ["path", "format"],
            ),
            lambda arguments: [text_content(export_recording(cutter, arguments))],
        ),
    ]
