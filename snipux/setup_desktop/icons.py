"""The app icon, in the hicolor theme."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from .. import log
from ..design import PACKAGE_DIR
from . import xdg

# Derived from PACKAGE_DIR so this resolves correctly inside a PyInstaller
# bundle too, not just a checkout.
LOGO_DIR = PACKAGE_DIR / "design" / "logo"

# Matches the vendored logo/snipux-<size>.png files -- SNX-81: not
# design/logo/snipux.png (the unsized master), and not anything else that
# could later land in the same directory.
_LOGO_SIZE_RE = re.compile(r"^snipux-(\d+)\.png$")


def vendored_icons() -> list[tuple[int, Path]]:
    """`(size, path)` of each icon this copy of snipux ships, in the order of
    their file names."""
    matches = [
        (_LOGO_SIZE_RE.match(path.name), path) for path in sorted(LOGO_DIR.glob("snipux-*.png"))
    ]
    return [(int(match.group(1)), path) for match, path in matches if match is not None]


def install_icons(hicolor_dir: Path | None = None) -> bool:
    """Copy each vendored `design/logo/snipux-<size>.png` into the user's
    hicolor icon theme, at `hicolor_dir/<size>x<size>/apps/snipux.png` --
    the layout GNOME's app list and the window switcher actually search
    when they resolve the desktop entry's `Icon=snipux` (SNX-81), rather
    than a literal path the theme lookup never looks at.

    Returns whether at least one size was installed, so `run_setup()` can
    print an accurate report the same way its other steps do. Each size is
    attempted independently and a failure on one (e.g. a read-only
    `~/.local/share`) is reported and skipped rather than raised -- the
    same "one step failing must not stop the rest" rule CLAUDE.md states
    for capture backends, applied per-size here so one unwritable
    directory doesn't also take out the sizes after it.
    """
    if hicolor_dir is None:
        hicolor_dir = xdg.hicolor_dir()

    installed_sizes = []
    for size, path in vendored_icons():
        target_dir = hicolor_dir / f"{size}x{size}" / "apps"
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target_dir / "snipux.png")
        except OSError as exc:
            log.note(f"Note: could not install the {size}x{size} icon into {target_dir}: {exc}")
            continue
        installed_sizes.append(str(size))

    if installed_sizes:
        print(f"Icon theme entries ({', '.join(installed_sizes)}px) written under {hicolor_dir}")
    else:
        log.note(f"Note: no icon theme entries were written under {hicolor_dir}")

    return bool(installed_sizes)


def remove_icons(hicolor_dir: Path | None = None) -> bool:
    """Delete every `hicolor_dir/<size>x<size>/apps/snipux.png` that
    `install_icons()` may have written -- the counterpart step for
    `--remove`.

    Looks for whatever is actually there (`hicolor_dir/*/apps/snipux.png`)
    rather than only the sizes this installed copy of snipux currently
    vendors, so an icon left behind by an older version with a different
    size set still gets cleaned up. Each file is removed independently and a
    failure on one (e.g. a read-only `~/.local/share`) is reported and
    skipped rather than raised -- the same "one step failing must not stop
    the rest" rule CLAUDE.md states for capture backends, applied per-size
    here as `install_icons()` already does on the way in.
    """
    if hicolor_dir is None:
        hicolor_dir = xdg.hicolor_dir()

    removed_sizes = []
    for target in sorted(hicolor_dir.glob("*/apps/snipux.png")):
        size = target.parent.parent.name
        try:
            target.unlink()
        except OSError as exc:
            log.note(f"Note: could not remove the {size} icon at {target}: {exc}")
            continue
        removed_sizes.append(size)

    if removed_sizes:
        print(f"Icon theme entries ({', '.join(removed_sizes)}) removed from {hicolor_dir}")
    else:
        log.note(f"Note: no icon theme entries were found under {hicolor_dir}")

    return bool(removed_sizes)
