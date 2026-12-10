"""What is known of a saved capture that its file does not say: the window it
was taken of, and how long a recording runs. `recents.json` beside
`config.json`, only for files on the Recent list or pinned.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from . import store
from .pins import pinned_paths
from .saving import load_recent_captures

# A window's title can be a whole paragraph.
_TITLE_CHARS = 200


class CaptureDetail(NamedTuple):
    window: str = ""
    duration: str = ""


def details_path(config_dir: Path | None = None) -> Path:
    return (config_dir or store.default_config_dir()) / "recents.json"


def load_capture_details(config_dir: Path | None = None) -> dict[Path, CaptureDetail]:
    stored = store.read_document(details_path(config_dir)).get("captures")
    if not isinstance(stored, dict):
        return {}
    return {
        Path(path): CaptureDetail(_text(held, "window"), _text(held, "duration"))
        for path, held in stored.items()
        if path and isinstance(held, dict)
    }


def save_capture_detail(
    path: Path, *, window: str = "", duration: str = "", config_dir: Path | None = None
) -> bool:
    """Keep what is given of `path`, and forget whatever has since left both
    lists."""
    details = load_capture_details(config_dir)
    before = details.get(path, CaptureDetail())
    details[path] = CaptureDetail(
        window[:_TITLE_CHARS] or before.window, duration or before.duration
    )
    listed = {*load_recent_captures(config_dir), *pinned_paths(config_dir), path}
    document = {
        "captures": {
            str(each): held._asdict()
            for each, held in details.items()
            if each in listed and any(held)
        }
    }
    return store.write_document(details_path(config_dir), document)


def _text(held: dict, name: str) -> str:
    value = held.get(name)
    return value if isinstance(value, str) else ""
