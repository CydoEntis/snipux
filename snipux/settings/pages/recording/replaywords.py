"""What Instant replay's choices are called, and a size in words."""

from __future__ import annotations

from ....config import replay as stored
from ....i18n import tr
from .capture import frame_rate_label


def keep_options() -> list[tuple[int, str]]:
    return [
        (seconds, tr("{n} s", n=seconds) if seconds < 60 else tr("{n} min", n=seconds // 60))
        for seconds in stored.KEEP_CHOICES
    ]


def resolution_options() -> list[tuple[str, str]]:
    names = {"native": tr("Native"), "1080": "1080p", "720": "720p"}
    return [(value, names[value]) for value in stored.RESOLUTIONS]


def frame_rate_options() -> list[tuple[int, str]]:
    return [(rate, frame_rate_label(rate)) for rate in stored.FRAME_RATES]


def quality_options() -> list[tuple[str, str]]:
    names = {"low": tr("Low"), "medium": tr("Medium"), "high": tr("High")}
    return [(value, names[value]) for value in stored.QUALITIES]


def sound_options() -> list[tuple[str, str]]:
    names = {
        "off": tr("None"), "system": tr("Computer"), "mic": tr("Microphone"),
        "both": tr("Computer and microphone"),
    }
    return [(value, names[value]) for value in stored.SOUNDS]


def after_options() -> list[tuple[str, str, str]]:
    return [
        ("save", tr("Just save it"), tr("The whole buffer, the whole screen, at once.")),
        ("open", tr("Save and open it in the editor"), tr("To trim it straight away.")),
        ("ask", tr("Ask each time"),
         tr("How much to save, and the whole screen or the window in front.")),
    ]


def cleanup_options() -> list[tuple[int, str]]:
    return [(days, tr("{n} days", n=days)) for days in stored.CLEANUP_DAYS]


def size_text(size: int) -> str:
    """"850 MB", "1.4 GB"."""
    megabytes = size / (1024 * 1024)
    if megabytes < 1024:
        return tr("{size} MB", size=f"{megabytes:.0f}")
    return tr("{size} GB", size=f"{megabytes / 1024:.1f}")
