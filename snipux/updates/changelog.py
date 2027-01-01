"""Reading CHANGELOG.md, which every download carries."""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

from ..design import PACKAGE_DIR

_NAME = "CHANGELOG.md"
# In a download it is beside the package's own files, in a checkout above them.
_PLACES = (PACKAGE_DIR / _NAME, PACKAGE_DIR.parent / _NAME)
_SHOWN = 6

_VERSION = re.compile(r"^## (\S+)(?: — (\d{4}-\d{2}-\d{2}))?\s*$")
_UNRELEASED = "Unreleased"


@dataclasses.dataclass
class Changed:
    """One version. `version` is empty for what is not released yet, and
    `parts` are ("Added", entries) and the like, a name possibly empty."""

    version: str
    date: str = ""
    parts: list[tuple[str, list[str]]] = dataclasses.field(default_factory=list)


def newest_changes(places: tuple[Path, ...] = _PLACES, limit: int = _SHOWN) -> list[Changed]:
    """The newest versions first, or none where the file cannot be read."""
    for place in places:
        try:
            text = place.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        return [found for found in read(text) if found.parts][:limit]
    return []


def read(text: str) -> list[Changed]:
    releases: list[Changed] = []
    for line in text.splitlines():
        heading = _VERSION.match(line)
        if heading is not None:
            version, date = heading.groups()
            releases.append(Changed("" if version == _UNRELEASED else version, date or ""))
        elif releases:
            _read_line(releases[-1], line)
    return releases


def _read_line(release: Changed, line: str) -> None:
    if line.startswith("### "):
        release.parts.append((line[4:].strip(), []))
    elif line.startswith("- "):
        if not release.parts:
            release.parts.append(("", []))
        release.parts[-1][1].append(line[2:].strip())
    elif line.startswith("  ") and release.parts and release.parts[-1][1]:
        entries = release.parts[-1][1]
        entries[-1] = f"{entries[-1]} {line.strip()}"
