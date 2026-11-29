"""Where the desktop looks for what setup writes."""

from __future__ import annotations

import os
from pathlib import Path


def config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))


def data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share")))


def applications_dir() -> Path:
    return data_home() / "applications"


def autostart_dir() -> Path:
    return config_home() / "autostart"


def hicolor_dir() -> Path:
    return data_home() / "icons" / "hicolor"
