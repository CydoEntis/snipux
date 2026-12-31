"""The lessons about video."""

from __future__ import annotations

from typing import Mapping

from snipux.i18n import tr
from snipux.tour.pages import key_caps

from .model import PAGE_PREFIX, RECORD, RECORD_KEYS, REPLAY_KEYS, Scene, Step


def record_and_trim(keys: Mapping[str, str | None]) -> list[Step]:
    return [
        Step(tr("Switch to Record"), tr(
            "Press the record shortcut. Or start a snip and click Record at "
            "the top, or press R."
        ), Scene("chooser", "record"), key_caps(keys.get(RECORD_KEYS)), RECORD),
        Step(tr("Choose the area, then Record"), tr(
            "Drag a box, or click a window. The bar under it turns the "
            "microphone, the computer's sound, the webcam and the mouse on or "
            "off. Press Record, or Enter, to start."
        ), Scene("select", "record", "record"), ("Enter",), RECORD),
        Step(tr("Stop when you are done"), tr(
            "A small bar shows the time. Pause takes a break; Stop finishes "
            "the recording, and it is copied, saved or opened, whichever you "
            "chose on the bar."
        ), Scene("recording", "stop"), action=RECORD),
        Step(tr("Trim it and export"), tr(
            "In the editor, drag either end of the timeline in to cut the start "
            "and the end. Then export it as MP4, WebM or GIF."
        ), Scene("player", "export", "trim"), action=RECORD),
    ]


def instant_replay(keys: Mapping[str, str | None]) -> list[Step]:
    return [
        Step(tr("Turn it on"), tr(
            "Turn on Instant replay in Settings, under Recordings. Snipux then "
            "keeps the last stretch of your screen, from 30 seconds to an hour, "
            "without saving anything."
        ), Scene("settings", "replay", "toggle"), action=PAGE_PREFIX + "recording"),
        Step(tr("Save what just happened"), tr(
            "Press the Save replay shortcut, or choose it in the tray menu "
            "under Instant replay. Pick how much to keep, then press Save."
        ), Scene("replay", "save"), key_caps(keys.get(REPLAY_KEYS)),
            PAGE_PREFIX + "recording"),
    ]
