"""Asking GitHub what the newest release is."""

from __future__ import annotations

import dataclasses
import json
import re
from typing import Callable

from PySide6.QtCore import QObject, Signal

from .. import log
from ..worker import start_thread
from .channel import NIGHTLY, STABLE
from .request import network_errors, open_url, why
from .versions import canonical, is_nightly, sort_key

LATEST_RELEASE_URL = "https://api.github.com/repos/CydoEntis/snipux/releases/latest"
# The nightly channel's one request: the newest releases, pre-releases
# included. Sorted newest first, and with at most seven nightlies kept at a
# time, thirty always reaches the newest stable release as well.
RELEASES_URL = "https://api.github.com/repos/CydoEntis/snipux/releases?per_page=30"
# For a person: where the files and what changed are.
RELEASES_PAGE_URL = "https://github.com/CydoEntis/snipux/releases/latest"
ALL_RELEASES_URL = "https://github.com/CydoEntis/snipux/releases"

# Long enough for a slow connection, short enough that a wedged proxy does
# not leave a thread sitting there for the rest of the session.
_TIMEOUT_SECONDS = 6.0

_DIGEST_RE = re.compile(r"^sha256:([0-9a-f]{64})$")

# A nightly's tag names its day, not its version: that is in its title.
_NIGHTLY_TAG_PREFIX = "nightly-"


def fetch_latest_version(opener: Callable[[str], bytes] | None = None) -> str | None:
    """The newest released version, as GitHub reports it, or None.

    `opener` is the network call, injected so a test can answer without
    reaching the internet -- the suite must never depend on a release
    existing, on GitHub being up, or on this machine having a connection.
    """
    fetch = opener if opener is not None else _read_release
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
    """The newest stable release, or None when the question could not be
    answered. `failed` is told why, in a sentence for the user, when the
    request is what did not work.

    `opener` is the network call, injected so a test can answer without
    reaching the internet -- the suite must never depend on a release
    existing, on GitHub being up, or on this machine having a connection.
    """
    payload = _fetch(LATEST_RELEASE_URL, opener, failed)
    try:
        return _release_from(json.loads(payload)) if payload is not None else None
    except ValueError:
        return None


def fetch_newest_release(
    channel: str,
    opener: Callable[[str], bytes] | None = None,
    *,
    failed: Callable[[str], None] = lambda why: None,
) -> Release | None:
    """The newest release on `channel`: `fetch_latest_release` for the
    stable one, and for the nightly one the newest of the releases GitHub
    lists, nightly or stable. Still one request either way."""
    if channel != NIGHTLY:
        return fetch_latest_release(opener, failed=failed)
    payload = _fetch(RELEASES_URL, opener, failed)
    try:
        listed = json.loads(payload) if payload is not None else None
    except ValueError:
        return None
    if not isinstance(listed, list):
        return None
    found = [_release_from(body) for body in listed if not _is_draft(body)]
    readable = [
        release for release in found
        if release is not None and sort_key(release.version) is not None
    ]
    return max(readable, key=lambda release: sort_key(release.version), default=None)


def _fetch(url: str, opener, failed: Callable[[str], None]) -> bytes | None:
    fetch = opener if opener is not None else _read_release
    try:
        return fetch(url)
    except network_errors() as exc:
        log.note(f"Note: could not check for updates: {exc}")
        failed(why(exc))
        return None


def _is_draft(body) -> bool:
    return isinstance(body, dict) and body.get("draft") is True


def _release_from(body) -> Release | None:
    """One release as the API describes it, or None when it cannot be read."""
    try:
        version = _version_of(body["tag_name"], body.get("name"))
        assets, digests = _files_of(body.get("assets") or [])
    except (KeyError, TypeError, AttributeError):
        return None
    if version is None:
        return None
    return Release(version=version, assets=assets, digests=digests)


def _version_of(tag, title) -> str | None:
    """A stable release's number is its tag, `v1.16.0`. A nightly's tag is
    its day, `nightly-20261213`, and its title ends with its number,
    `snipux 1.17.0-nightly.20261213`."""
    if not isinstance(tag, str):
        return None
    if not tag.startswith(_NIGHTLY_TAG_PREFIX):
        return tag.lstrip("v") or None
    words = title.split() if isinstance(title, str) else []
    version = canonical(words[-1]) if words else None
    return version if version is not None and is_nightly(version) else None


def _files_of(entries) -> tuple[dict[str, str], dict[str, str]]:
    assets = {}
    digests = {}
    for asset in entries:
        try:
            assets[asset["name"]] = asset["browser_download_url"]
        except (KeyError, TypeError):
            continue  # one malformed entry is not a reason to know nothing
        digest = asset.get("digest")
        if isinstance(digest, str):
            digests[asset["name"]] = digest
    return assets, digests


def _read_release(url: str) -> bytes:
    headers = {"Accept": "application/vnd.github+json"}
    with open_url(url, _TIMEOUT_SECONDS, headers) as response:
        return response.read()


class UpdateCheck(QObject):
    """One check, off the UI thread, reporting back through `finished`.

    A plain `threading.Thread` rather than a QThread: there is no Qt object
    living in that thread and nothing to keep alive after the one call, so
    the only thing needed from Qt is the signal, which marshals the result
    back to the thread this object lives in.

    `finished` carries the newest `Release` on `channel`, or None when the
    check could not be made -- the same two outcomes `fetch_newest_release`
    has. It is a
    `Release` and not just a version string because `AppController` reads
    `.version` and the download URLs off it.
    """

    finished = Signal(object)

    def __init__(
        self,
        opener: Callable[[str], bytes] | None = None,
        parent=None,
        *,
        channel: str = STABLE,
    ):
        super().__init__(parent)
        self._opener = opener
        self._channel = channel
        # Why there is no answer, where that is known. Set before `finished`
        # is emitted, read after it arrives.
        self.failure = ""

    def start(self) -> None:
        # Daemon: quitting Snipux must not wait on a request that a dead
        # network will not answer for another few seconds.
        start_thread(self, self._run, "snipux-update-check")

    def _run(self) -> None:
        self.finished.emit(
            fetch_newest_release(self._channel, self._opener, failed=self._on_failed)
        )

    def _on_failed(self, why: str) -> None:
        self.failure = why
