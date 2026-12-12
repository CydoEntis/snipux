"""`start_recording`, `stop_recording` and `record_screen`."""

from __future__ import annotations

from ..toolbox import Tool, ToolError, text_content
from . import arguments as read
from .machine import Machine
from .recent import SHOWN_WITH_OPEN_IN_EDITOR
from .recorder import AUDIO_CHOICES, Recorder
from .targets import TARGET_PROPERTIES, chosen_area

# Long enough for a demonstration, short enough that a client waiting on the
# reply does not give up first. Longer ones are start_recording and stop.
MOST_SECONDS = 300

_AUDIO = {
    "type": "string",
    "enum": list(AUDIO_CHOICES),
    "default": "off",
    "description": (
        "Sound to record: off, mic (the microphone), system (what the computer "
        "plays) or both. A choice this computer cannot record fails with the reason."
    ),
}

_WHERE = (
    "the whole desktop, or one screen, region or window (give at most one; screen "
    "positions are logical pixels in virtual-desktop coordinates)"
)

_FILE = (
    "The file goes where Snipux saves recordings, as an .mp4, or whatever this "
    f"system's recorder writes. {SHOWN_WITH_OPEN_IN_EDITOR}"
)


def _start(machine: Machine, recorder: Recorder, arguments: dict) -> str:
    area = chosen_area(arguments, machine)
    audio = read.choice(arguments, "audio", "off", AUDIO_CHOICES)
    return recorder.start(area, audio)


def _record_for(machine: Machine, recorder: Recorder, arguments: dict) -> list[dict]:
    seconds = read.number(arguments, "seconds")
    if not 1 <= seconds <= MOST_SECONDS:
        raise ToolError(f"'seconds' must be from 1 to {MOST_SECONDS}, not {seconds:g}.")
    _start(machine, recorder, arguments)
    machine.wait(seconds)
    return [text_content(recorder.stop())]


def recording_tools(machine: Machine, recorder: Recorder) -> list[Tool]:
    target = {**TARGET_PROPERTIES, "audio": _AUDIO}
    return [
        Tool(
            "start_recording",
            f"Start recording the screen: {_WHERE}. One recording at a time; it goes "
            f"on until stop_recording. {_FILE}",
            {"type": "object", "properties": target, "additionalProperties": False},
            lambda arguments: [text_content(_start(machine, recorder, arguments))],
        ),
        Tool(
            "stop_recording",
            "Stop the recording start_recording began, and reply with the path of "
            f"the video file and how long it is. {SHOWN_WITH_OPEN_IN_EDITOR}",
            {"type": "object", "properties": {}, "additionalProperties": False},
            lambda arguments: [text_content(recorder.stop())],
        ),
        Tool(
            "record_screen",
            f"Record the screen for a number of seconds, then stop and reply with the "
            f"path of the video file: {_WHERE}. Up to {MOST_SECONDS} seconds; for "
            f"longer, use start_recording and stop_recording. {_FILE}",
            {
                "type": "object",
                "properties": {
                    "seconds": {"type": "number", "minimum": 1, "maximum": MOST_SECONDS},
                    **target,
                },
                "required": ["seconds"],
                "additionalProperties": False,
            },
            lambda arguments: _record_for(machine, recorder, arguments),
        ),
    ]
