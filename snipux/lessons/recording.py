"""The lessons about video."""

from __future__ import annotations

from snipux.i18n import tr
from snipux.tour import Page


def record_and_trim() -> list[Page]:
    return [
        Page("record", tr("Start a recording"), tr(
            "Start a snip and pick Screen recording at the top, then choose "
            "the area, a window or the whole screen. Stop it from the tray "
            "when you are done."
        )),
        Page("scissors", tr("Cut it down"), tr(
            "The player opens the recording. Trim the ends, cut pieces out of "
            "the middle, play stretches 2×, 4× or 8× faster, or cut every long "
            "pause at once."
        )),
        Page("zoom", tr("Show what matters"), tr(
            "Zoom in on part of the picture, by hand or wherever you clicked, "
            "and blur or hide anything private for as long as it is on screen."
        )),
        Page("save", tr("Export it"), tr(
            "Export as MP4, WebM or GIF, or save a single frame as a picture."
        )),
    ]


def instant_replay() -> list[Page]:
    return [
        Page("timer", tr("It is already recording"), tr(
            "Turn on Instant replay in Settings, under Recordings, and Snipux "
            "keeps the last stretch of your screen, from 30 seconds to an hour."
        )),
        Page("save", tr("Save it after the fact"), tr(
            "When something worth keeping has just happened, use the Save "
            "replay shortcut or the tray menu. The last minutes are saved, and "
            "you can trim them straight away."
        )),
    ]
