"""Asking GitHub what the newest release is."""

from __future__ import annotations

import dataclasses
import json
import re
import threading
from typing import Callable

from PyQt6.QtCore import QObject, pyqtSignal

from .. import log
from .request import network_errors, open_url, why

LATEST_RELEASE_URL = "https://api.github.com/repos/CydoEntis/snipux/releases/latest"
# For a person: where the files and what changed are.
RELEASES_PAGE_URL = "https://github.com/CydoEntis/snipux/releases/latest"

# Long enough for a slow connection, short enough that a wedged proxy does
# not leave a thread sitting there for the rest of the session.
_TIMEOUT_SECONDS = 6.0

_DIGEST_RE = re.compile(r"^sha256:([0-9a-f]{64})$")

_VERSION_RE = re.compile(r"^v?(\d+(?:\.\d+)*)")


def parse_version(text: str) -> tuple[int, ...] | None:
    """`"v1.0.2"` -> `(1, 0, 2)`, or None for anything that is not a
    plain dotted version.

    Anything after the numbers -- `1.1.0-rc1`, `1.1.0+build` -- is ignored
    rather than parsed: this only has to answer "is that bigger than mine",
    and a pre-release that compares equal to its final version is a better
    answer than a crash.
    """
    match = _VERSION_RE.match(text.strip())
    if match is None:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def is_newer(candidate: str, current: str) -> bool:
    """Whether `candidate` is a later version than `current`.

    False when either is unparseable: an answer nobody can read is not
    grounds for telling someone to go and download something.
    """
    new, mine = parse_version(candidate), parse_version(current)
    if new is None or mine is None:
        return False
    # Zero-padded so 1.1 and 1.1.0 compare equal rather than by length.
    length = max(len(new), len(mine))
    return new + (0,) * (length - len(new)) > mine + (0,) * (length - len(mine))


def fetch_latest_version(opener: Callable[[str], bytes] | None = None) -> str | None:
    """The newest released version, as GitHub reports it, or None.

    `opener` is the network call, injected so a test can answer without
    reaching the internet -- the suite must never depend on a release
    existing, on GitHub being up, or on this machine having a connection.
    """
    fetch = opener if opener is not None else _read_latest_release
    try:
        payload = fetch(LATEST_RELEASE_URL)
    except network_errors():
        return None

    try:
        tag = json.loads(payload)["tag_name"]
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(tag, str):
        return None
    return tag.lstrip("v") or None


@dataclasses.dataclass(frozen=True)
class Release:
    """What the Releases API says about the newest release: the version,
    and every file attached to it by name.

    `assets` maps a filename to its download URL -- the platform seam picks
    which one belongs to the running build, because that is the one thing
    this module cannot know. A pip install has no file here at all.

    `digests` maps a filename to the `digest` GitHub publishes for it,
    `"sha256:<hex>"`, for the files that have one.
    """

    version: str
    assets: dict[str, str] = dataclasses.field(default_factory=dict)
    digests: dict[str, str] = dataclasses.field(default_factory=dict)

    def asset(self, name: str) -> str | None:
        return self.assets.get(name)

    def sha256(self, name: str) -> str | None:
        """The SHA-256 GitHub published for `name`, as lowercase hex, or
        None when it published none or one in a form not understood.

        None means "cannot be verified", and the caller must not install on
        it: this file is run silently with the user's rights, and HTTPS
        alone says only that some GitHub host answered. GitHub has attached
        a digest to every release file uploaded since mid-2025, so in
        practice this is None only if that changes.
        """
        match = _DIGEST_RE.match(self.digests.get(name, "").strip().lower())
        return match.group(1) if match else None


def fetch_latest_release(
    opener: Callable[[str], bytes] | None = None,
    *,
    failed: Callable[[str], None] = lambda why: None,
) -> Release | None:
    """The newest release, or None when the question could not be answered.
    `failed` is told why, in a sentence for the user, when the request is
    what did not work.

    `opener` is the network call, injected so a test can answer without
    reaching the internet -- the suite must never depend on a release
    existing, on GitHub being up, or on this machine having a connection.
    """
    fetch = opener if opener is not None else _read_latest_release
    try:
        payload = fetch(LATEST_RELEASE_URL)
    except network_errors() as exc:
        log.note(f"Note: could not check for updates: {exc}")
        failed(why(exc))
        return None

    try:
        body = json.loads(payload)
        tag = body["tag_name"]
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(tag, str) or not tag.lstrip("v"):
        return None

    assets = {}
    digests = {}
    for asset in body.get("assets") or []:
        try:
            assets[asset["name"]] = asset["browser_download_url"]
        except (KeyError, TypeError):
            continue  # one malformed entry is not a reason to know nothing
        digest = asset.get("digest")
        if isinstance(digest, str):
            digests[asset["name"]] = digest
    return Release(version=tag.lstrip("v"), assets=assets, digests=digests)


def _read_latest_release(url: str) -> bytes:
    headers = {"Accept": "application/vnd.github+json"}
    with open_url(url, _TIMEOUT_SECONDS, headers) as response:
        return response.read()


class UpdateCheck(QObject):
    """One check, off the UI thread, reporting back through `finished`.

    A plain `threading.Thread` rather than a QThread: there is no Qt object
    living in that thread and nothing to keep alive after the one call, so
    the only thing needed from Qt is the signal, which marshals the result
    back to the thread this object lives in.

    `finished` carries the newest `Release`, or None when the check could
    not be made -- the same two outcomes `fetch_latest_release` has. It is a
    `Release` and not just a version string because `AppController` reads
    `.version` and the download URLs off it.
    """

    finished = pyqtSignal(object)

    def __init__(self, opener: Callable[[str], bytes] | None = None, parent=None):
        super().__init__(parent)
        self._opener = opener
        # Why there is no answer, where that is known. Set before `finished`
        # is emitted, read after it arrives.
        self.failure = ""

    def start(self) -> None:
        thread = threading.Thread(target=self._run, name="snipux-update-check")
        # Daemon: quitting Snipux must not wait on a request that a dead
        # network will not answer for another few seconds.
        thread.daemon = True
        thread.start()

    def _run(self) -> None:
        self.finished.emit(
            fetch_latest_release(self._opener, failed=self._on_failed)
        )

    def _on_failed(self, why: str) -> None:
        self.failure = why
