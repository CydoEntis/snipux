"""`snipux --update`: the tray's Update item, from a terminal."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from snipux import __version__, platform, setup_desktop, updates
from snipux.platform import package


def run_update(*, opener=None, temp_dir: Path | None = None) -> int:
    """Update the way this build is updated: an AppImage in a folder it can
    write to replaces itself, and anything else is told how.

    `opener` and `temp_dir` are the AppImage route's two requests and its
    download folder, injected so a test reaches neither the network nor the
    real temp directory.
    """
    if platform.is_linux() and platform.current.update_asset_name(__version__):
        return _update_appimage(opener, temp_dir)
    if getattr(sys, "frozen", False):
        print(f"This build cannot update itself. {_how_to_replace_this_build()}")
        return 1
    print(package.manual_update_hint())
    return 1


def _how_to_replace_this_build() -> str:
    """Each standalone build is replaced differently -- telling a Linux user
    to download snipux.exe is worse than saying nothing. $APPIMAGE is AppRun's
    own marker (setup_desktop.find_console_script() reads it for the same
    reason); anything else frozen on Linux came from the .deb."""
    if os.environ.get("APPIMAGE"):
        # Reached only by an AppImage that cannot replace itself: one
        # in a folder this user may not write to.
        return (
            "This AppImage is in a folder Snipux cannot write to, so "
            "update it the way it was installed, or download the newest "
            "Snipux AppImage from the Releases page."
        )
    if platform.is_linux():
        return (
            "Download the newest snipux .deb and install it over this "
            "one: sudo apt install ./snipux_<version>_amd64.deb"
        )
    return (
        "Pick Check for updates in the Snipux tray menu, or quit Snipux, then "
        "download the newest snipux.exe and run it -- it replaces this copy."
    )


class _CannotUpdate(Exception):
    """Why an AppImage was not updated, in the user's words."""


def _update_appimage(opener=None, temp_dir: Path | None = None) -> int:
    """`snipux --update` from an AppImage: the tray's Update item, from a
    terminal. Asks what the newest release is, downloads its AppImage,
    checks it against the SHA-256 the release published, and puts it where
    this one is.

    It does not restart the snipux that is running. That one is a
    different process, it may be in the middle of a recording, and nothing
    in its protocol asks it to quit -- so this says to restart it.
    """
    try:
        release = _newest_release(opener)
        channel = setup_desktop.load_update_channel()
        if not updates.should_offer(release.version, __version__, channel):
            print(f"Snipux {updates.shown(__version__)} is the newest version.")
            return 0
        _install_appimage(_download_appimage(release, opener, temp_dir))
    except _CannotUpdate as exc:
        print(exc)
        return 1
    print(
        f"Updated to Snipux {updates.shown(release.version)}. Quit Snipux from the tray and "
        "open it again to start the new version."
    )
    return 0


def _newest_release(opener) -> updates.Release:
    reasons: list[str] = []
    release = updates.fetch_newest_release(
        setup_desktop.load_update_channel(), opener, failed=reasons.append
    )
    if release is None:
        why = reasons[0] if reasons else updates.OFFLINE
        raise _CannotUpdate(f"Could not check for updates. {why}")
    return release


def _download_appimage(
    release: updates.Release, opener, temp_dir: Path | None
) -> Path:
    asset = platform.current.update_asset_name(release.version)
    url = release.asset(asset) if asset else None
    if url is None:
        raise _CannotUpdate(
            f"Snipux {updates.shown(release.version)} is available, but it has no AppImage "
            "for this machine. "
            f"{platform.current.manual_update_hint(release.version)}"
        )
    sha256 = release.sha256(asset)
    if sha256 is None:
        raise _CannotUpdate(
            f"Snipux {updates.shown(release.version)} cannot be verified from here, so it "
            "was not downloaded. Install it from the Releases page."
        )
    print(f"Downloading Snipux {updates.shown(release.version)}…")
    updates.remove_old_downloads(temp_dir)
    destination = updates.new_download_dir(temp_dir) / asset
    reasons: list[str] = []
    result = updates.download(
        url, destination, opener, sha256=sha256, failed=reasons.append
    )
    if result is updates.DownloadResult.MISMATCHED:
        raise _CannotUpdate(
            "The update that was downloaded is not the file Snipux published, "
            "so it was not installed. Try again, or install it from the "
            "Releases page."
        )
    if result is not updates.DownloadResult.WRITTEN:
        why = reasons[0] if reasons else updates.OFFLINE
        raise _CannotUpdate(f"Could not download the update. {why}")
    return destination


def _install_appimage(downloaded: Path) -> None:
    try:
        installed = platform.current.install_update(downloaded)
    except platform.UpdateError as exc:
        raise _CannotUpdate(str(exc)) from exc
    if not installed:
        raise _CannotUpdate(
            "Could not install the update. Install it from the Releases page."
        )
