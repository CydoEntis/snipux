"""What a tile says about its file: when it was made, and how long it runs."""

from __future__ import annotations

import datetime
from pathlib import Path

from .. import history, setup_desktop
from ..i18n import tr


def when_saved(path: Path) -> str:
    try:
        moment = datetime.datetime.fromtimestamp(path.stat().st_mtime)
    except OSError:
        return ""
    if moment.date() == datetime.date.today():
        return tr("Today {time}", time=moment.strftime("%H:%M"))
    return history.when(moment)


def clock(seconds: float) -> str:
    """"0:10", or nothing for a length not known yet."""
    if seconds <= 0:
        return ""
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes}:{rest:02d}"


def written_down(path: Path) -> str:
    """How long Snipux noted a recording ran, when it made it."""
    detail = setup_desktop.load_capture_details().get(path)
    return detail.duration if detail is not None else ""


def note(when: str, duration: str) -> str:
    return " · ".join(part for part in (when, duration) if part)
