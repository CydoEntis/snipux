"""`snipux --update`: install the newest Snipux over this one.

The command it runs is exactly what the README documents -- it is not a
second update mechanism, it is the same one with something memorable in front
of it, so nobody has to keep a seventy-character URL where they can find it
again.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from snipux import __version__, platform, updates

# What `--update` installs. The package name, not a URL: snipux is on PyPI,
# so pip resolves the newest release itself, and compares the published
# version against the installed one rather than downloading Qt again to land
# the same code.
UPDATE_TARGET = "snipux"


def run_update(runner=None, *, opener=None, temp_dir: Path | None = None) -> int:
    """Update the way this build is updated: an AppImage in a folder it can
    write to replaces itself, the same way the tray's Update item does, any
    other standalone build is told how, and the rest is pip's.

    `runner` is the subprocess call, injected so the tests can assert on
    the command without this actually reaching the network or the
    filesystem; `opener` and `temp_dir` are the same for the AppImage
    route's two requests and its download folder.
    """
    if platform.is_linux() and platform.current.update_asset_name(__version__):
        return _update_appimage(opener, temp_dir)
    if getattr(sys, "frozen", False):
        # `sys.executable` is snipux.exe rather than an interpreter here, so
        # `-m pip` would fail with something unreadable.
        print(
            "This is a standalone build, which pip cannot update. "
            f"{_how_to_replace_this_build()}"
        )
        return 1
    return _update_with_pip(runner if runner is not None else subprocess.call)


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


def _update_with_pip(run) -> int:
    """`sys.executable -m pip`, never a bare `pip`: the interpreter running
    Snipux is by definition the environment Snipux is installed into, and a
    `pip` on PATH may well belong to a different one -- which would report
    a cheerful success and upgrade nothing the user is running.

    `--upgrade` and not `--force-reinstall`. Both would fetch the newer
    code; only the first leaves the dependencies alone, and forcing would
    re-download the whole of Qt on every update. It also moves someone
    installed from the old GitHub archive URL onto the PyPI package: same
    distribution name, so pip replaces it in place.
    """
    command = [sys.executable, "-m", "pip", "install", "--upgrade", UPDATE_TARGET]
    print(f"Updating {UPDATE_TARGET} from PyPI")
    try:
        code = run(command)
    except OSError as exc:
        # No pip, or an interpreter that cannot be re-executed.
        print(f"Could not run pip: {exc}")
        return 1
    if code != 0:
        print("Update failed -- nothing was changed.")
        return code
    print(
        "Updated. Quit Snipux from the tray and press your capture shortcut "
        "to start the new version."
    )
    return 0


class _CannotUpdate(Exception):
    """Why an AppImage was not updated, in the user's words."""


def _update_appimage(opener=None, temp_dir: Path | None = None) -> int:
    """`snipux --update` from an AppImage: the tray's Update item, from a
    terminal. Asks what the newest release is, downloads its AppImage,
    checks it against the SHA-256 the release published, and puts it where
    this one is.

    It does not restart the snipux that is running. That one is a
    different process, it may be in the middle of a recording, and nothing
    in its protocol asks it to quit -- so this says to restart it, exactly
    as the pip route does.
    """
    try:
        release = _newest_release(opener)
        if not updates.is_newer(release.version, __version__):
            print(f"Snipux {__version__} is the newest version.")
            return 0
        _install_appimage(_download_appimage(release, opener, temp_dir))
    except _CannotUpdate as exc:
        print(exc)
        return 1
    print(
        f"Updated to Snipux {release.version}. Quit Snipux from the tray and "
        "open it again to start the new version."
    )
    return 0


def _newest_release(opener) -> updates.Release:
    reasons: list[str] = []
    release = updates.fetch_latest_release(opener, failed=reasons.append)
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
            f"Snipux {release.version} is available, but it has no AppImage "
            "for this machine. "
            f"{platform.current.manual_update_hint(release.version)}"
        )
    sha256 = release.sha256(asset)
    if sha256 is None:
        raise _CannotUpdate(
            f"Snipux {release.version} cannot be verified from here, so it "
            "was not downloaded. Install it from the Releases page."
        )
    print(f"Downloading Snipux {release.version}…")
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
