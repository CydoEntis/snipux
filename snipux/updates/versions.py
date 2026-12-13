"""Version numbers: reading them, putting them in order, and showing them.

A nightly build is numbered the way PEP 440 numbers a development release of
the next minor version: `1.17.0.dev20261213`, built on 13 December 2026 after
1.16.0. pip, the wheel and every comparison here agree on where that goes:
after 1.16.0 and before 1.17.0. It is the number in the package, in
`__version__` and in the names of the files on the release, so a nightly is
found and updated exactly the way a stable release is.

People see it as `1.17.0-nightly.20261213` (`shown`), which says what it is.
That form is read back too, since it is what a nightly release is titled.
"""

from __future__ import annotations

import re

# The release numbers, then a nightly's day in either of its two spellings.
# Anything after that -- `-rc1`, `+build` -- is ignored rather than refused:
# this only has to answer "is that bigger than mine", and a pre-release that
# compares equal to its final version is a better answer than a crash.
_VERSION_RE = re.compile(r"^v?(\d+(?:\.\d+)*)(?:(?:\.dev|-nightly\.)(\d+))?")


def parse_version(text: str) -> tuple[int, ...] | None:
    """`"v1.0.2"` -> `(1, 0, 2)`, or None for anything that is not a dotted
    version. Only the release numbers: a nightly's day is not among them."""
    match = _VERSION_RE.match(text.strip())
    if match is None:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def sort_key(text: str) -> tuple | None:
    """Something that sorts the way the versions do, or None.

    Trailing zeros are dropped so 1.1 and 1.1.0 are the same version, and a
    nightly sorts below the release it leads up to: 1.17.0.dev20261213 is
    `((1, 17), 0, 20261213)` and 1.17.0 is `((1, 17), 1, 0)`.
    """
    match = _VERSION_RE.match(text.strip())
    if match is None:
        return None
    numbers = [int(part) for part in match.group(1).split(".")]
    while numbers and numbers[-1] == 0:
        numbers.pop()
    day = match.group(2)
    if day is None:
        return (tuple(numbers), 1, 0)
    return (tuple(numbers), 0, int(day))


def is_newer(candidate: str, current: str) -> bool:
    """Whether `candidate` is a later version than `current`.

    False when either is unparseable: an answer nobody can read is not
    grounds for telling someone to go and download something.
    """
    new, mine = sort_key(candidate), sort_key(current)
    if new is None or mine is None:
        return False
    return new > mine


def is_nightly(version: str) -> bool:
    match = _VERSION_RE.match(version.strip())
    return match is not None and match.group(2) is not None


def canonical(text: str) -> str | None:
    """The number a version is stored and compared as: `v1.16.0` ->
    `1.16.0`, `1.17.0-nightly.20261213` -> `1.17.0.dev20261213`."""
    match = _VERSION_RE.match(text.strip())
    if match is None:
        return None
    numbers, day = match.groups()
    return numbers if day is None else f"{numbers}.dev{day}"


def shown(version: str) -> str:
    """`version` the way a person reads it: a nightly says it is one."""
    match = _VERSION_RE.match(version.strip())
    if match is None or match.group(2) is None:
        return version
    numbers, day = match.groups()
    return f"{numbers}-nightly.{day}"
