"""A Snipux that is not a standalone build: one run from its source folder,
or one left over from pip or pipx, which Snipux is no longer published
through. The same on every OS, so every platform's defaults use it."""

from __future__ import annotations

import sys
from pathlib import Path

from snipux.i18n import tr

# Where pip and pipx put what they install. Anything else imported `snipux`
# from a folder of its own: a git clone, or an editable install.
_PACKAGE_FOLDERS = {"site-packages", "dist-packages"}


def is_source_checkout() -> bool:
    """Whether this copy runs from its source folder."""
    if getattr(sys, "frozen", False):
        return False
    # snipux/platform/package.py: the folder holding `snipux` is two up.
    return Path(__file__).resolve().parents[2].name not in _PACKAGE_FOLDERS


def is_pip_install() -> bool:
    """pip, pipx or uv put this copy here, and nothing updates it any more."""
    return not getattr(sys, "frozen", False) and not is_source_checkout()


def source_hint() -> str:
    return tr("This copy runs from its source folder. Update it with `git pull`.")


def retired_hint() -> str:
    return tr(
        "Snipux no longer updates through pip. Download it from the Releases "
        "page; your settings carry over."
    )


def manual_update_hint() -> str:
    """How a copy that is not a standalone build is updated by hand."""
    return source_hint() if is_source_checkout() else retired_hint()
