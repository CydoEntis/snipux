"""The words for one of the recents: what kind it is, how old, which day."""

from __future__ import annotations

import datetime

from ..i18n import tr
from .catalog import Catalog
from .entries import Entry, is_recording, size_of, taken_at, text_of

SCREENSHOT, RECORDING, TEXT = "screenshot", "recording", "text"


def kind_of(entry: Entry) -> str:
    if text_of(entry) is not None:
        return TEXT
    return RECORDING if is_recording(entry) else SCREENSHOT


def kind_name(kind: str) -> str:
    return {SCREENSHOT: tr("Screenshot"), RECORDING: tr("Recording"), TEXT: tr("Text")}[kind]


def type_words(kind: str) -> str:
    """What a search for the type finds it by, in English and in the language
    in use."""
    english = {SCREENSHOT: "screenshot image", RECORDING: "recording video", TEXT: "text"}
    return f"{english[kind]} {kind_name(kind)}"


def _days_ago(moment: datetime.datetime, now: datetime.datetime) -> int:
    return (now.date() - moment.date()).days


def age_of(moment: datetime.datetime, now: datetime.datetime | None = None) -> str:
    """As short as a card's corner has room for."""
    now = now or datetime.datetime.now()
    days = _days_ago(moment, now)
    if days == 1:
        return tr("yesterday")
    if days > 1:
        return tr("{n}d", n=days)
    minutes = max(0, int((now - moment).total_seconds() // 60))
    if minutes < 1:
        return tr("now")
    return tr("{n}m", n=minutes) if minutes < 60 else tr("{n}h", n=minutes // 60)


def how_long_ago(moment: datetime.datetime, now: datetime.datetime | None = None) -> str:
    """`age_of`, as it reads in a sentence."""
    now = now or datetime.datetime.now()
    age = age_of(moment, now)
    if _days_ago(moment, now) > 0 or age == tr("now"):
        return age
    return tr("{age} ago", age=age)


def meta_of(entry: Entry, catalog: Catalog) -> str:
    """The line under the preview."""
    kind = kind_of(entry)
    parts = [kind_name(kind)]
    if kind == RECORDING:
        parts.append(catalog.duration_of(entry))
    size = size_of(entry)
    if size is not None:
        parts.append(f"{size[0]} × {size[1]}")
    parts.append(how_long_ago(taken_at(entry)))
    return " · ".join(part for part in parts if part)


def section_of(moment: datetime.datetime, now: datetime.datetime | None = None) -> str:
    """The grid's heading it goes under."""
    days = _days_ago(moment, now or datetime.datetime.now())
    if days <= 0:
        return tr("Today")
    if days == 1:
        return tr("Yesterday")
    return tr("Earlier this week") if days < 7 else tr("Older")
