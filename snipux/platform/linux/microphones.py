"""Linux's microphones, as PulseAudio names them -- which PipeWire serves
too, and both gpu-screen-recorder and ffmpeg accept."""

from __future__ import annotations

import os
import shutil
import subprocess

from snipux.i18n import tr

from ..base.sound import Microphone


def unavailable_reason() -> str:
    if shutil.which("pactl") is None:
        return tr("Choosing a microphone needs pactl, from pulseaudio-utils")
    return ""


def list_microphones(run=subprocess.run) -> list[Microphone]:
    try:
        # The C locale, because the field names read below are translated.
        result = run(
            ["pactl", "list", "sources"],
            capture_output=True,
            text=True,
            timeout=2,
            env={**os.environ, "LC_ALL": "C"},
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return parse(result.stdout) if result.returncode == 0 else []


def parse(listing: str) -> list[Microphone]:
    """`pactl list sources`, without the monitors: those are what the
    computer plays, which is System audio's job."""
    found = []
    name = ""
    for line in listing.splitlines():
        key, _, value = line.strip().partition(": ")
        if key == "Name":
            name = value
        elif key == "Description" and name:
            if not name.endswith(".monitor"):
                found.append(Microphone(name, value))
            name = ""
    return found
