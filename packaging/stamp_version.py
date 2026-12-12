"""Write a version number into pyproject.toml and snipux/__init__.py.

    python packaging/stamp_version.py 1.17.0.dev20261213

Only the nightly workflow runs this, inside its job and never committed:
a nightly's number is decided when it is built (docs/releasing.md). A
stable release is bumped by hand, in a commit, as it always was.

Both files, because each is read by something: the wheel's metadata comes
from pyproject.toml, and the app's own `__version__` -- what it reports,
compares and names its update files by -- from __init__.py.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# A plain release or a development one, in the form PEP 440 normalises to.
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(\.dev\d+)?$")

_FILES = (
    ("pyproject.toml", re.compile(r'^version = "[^"]+"$', re.MULTILINE), 'version = "{}"'),
    ("snipux/__init__.py", re.compile(r'^__version__ = "[^"]+"$', re.MULTILINE),
     '__version__ = "{}"'),
)


def stamp(version: str, root: Path = ROOT) -> None:
    if not _VERSION_RE.match(version):
        raise SystemExit(f"not a version this can stamp: {version!r}")
    for name, pattern, line in _FILES:
        path = root / name
        text = path.read_text(encoding="utf-8")
        stamped, count = pattern.subn(line.format(version), text)
        if count != 1:
            raise SystemExit(f"expected one version line in {name}, found {count}")
        path.write_text(stamped, encoding="utf-8")
        print(f"{name}: {version}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: stamp_version.py <version>")
    stamp(sys.argv[1])
