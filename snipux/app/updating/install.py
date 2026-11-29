"""Downloading the update a check found, and handing it to the platform."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PyQt6.QtCore import QTimer

from snipux import platform, updates
from snipux.app.notices import Notices
from snipux.app.updating.check import UpdateChecker

# How often a waiting update looks whether it can go ahead.
_WAIT_MS = 3000
_WAITS = "Snipux updates itself when you are done with it."


class UpdateInstaller:
    """`busy` says why snipux cannot be replaced just now, or None;
    `on_screen` whether something of it is still being looked at; and
    `restart` hands over to the version that was installed."""

    def __init__(
        self,
        checker: UpdateChecker,
        notices: Notices,
        *,
        busy: Callable[[], str | None],
        on_screen: Callable[[], bool],
        restart: Callable[[], None],
    ):
        self._checker = checker
        self._notices = notices
        self._busy = busy
        self._on_screen = on_screen
        self._restart = restart
        self._download: updates.Download | None = None
        # A downloaded update that came while a recording was running, and
        # what looks for the moment it can be installed.
        self._waiting: Path | None = None
        self._timer = QTimer()
        self._timer.setInterval(_WAIT_MS)
        self._timer.timeout.connect(self._install_waiting)

    def on_menu_item(self) -> None:
        """One menu item doing two jobs: it checks until a check has found
        something, and installs after that. Its label says which -- "Check
        for updates", then "Update to 1.2.0" -- so neither is a surprise.
        """
        if self._checker.available is not None:
            self.install_available()
            return
        self._checker.check()

    def install_available(self, opener=None, *, temp_dir: Path | None = None) -> None:
        """Download the release the check found, and hand it to the
        platform to apply.

        `opener` and `temp_dir` are passed only by tests, which must reach
        neither the network nor the real temp directory.
        """
        if self._waiting is not None:
            # Asked for again: now, if nothing is in the way of it.
            busy = self._busy()
            if busy is not None:
                self._notices.say(f"{busy} {_WAITS}")
                return
            self._install(self._stop_waiting())
            return
        if self._download is not None:
            # A second click while the first is still arriving: two
            # downloads would race to replace the same file.
            self._notices.say("Still downloading the update…")
            return
        self._start_download(opener, temp_dir)

    def _start_download(self, opener, temp_dir: Path | None) -> None:
        """Off the UI thread, for the same reason the check is: this is tens
        of megabytes, and a tray menu frozen for the length of a download
        looks like a crash.

        Only a file the release published a SHA-256 for: what is downloaded
        is run silently, so one that cannot be checked is not fetched at
        all and the user is sent to the Releases page instead.
        """
        release = self._checker.available
        asset = (
            platform.current.update_asset_name(release.version) if release else None
        )
        url = release.asset(asset) if (release and asset) else None
        if url is None:
            # Nothing to install after all -- fall back to asking.
            self._checker.check(opener)
            return

        sha256 = release.sha256(asset)
        if sha256 is None:
            self._notices.say(
                f"Snipux {release.version} cannot be verified from here, so it "
                "was not downloaded. Install it from the Releases page."
            )
            return

        self._notices.say(f"Downloading Snipux {release.version}…")
        updates.remove_old_downloads(temp_dir)
        destination = updates.new_download_dir(temp_dir) / asset
        download = updates.Download(url, destination, opener, sha256=sha256)
        download.finished.connect(self.on_downloaded)
        self._download = download
        download.start()

    def on_downloaded(self, path) -> None:
        """Apply what was downloaded, and then get out of its way.

        `install_update` returning True means this process is about to be
        replaced -- an installer cannot write over an exe that is still
        running, and an AppImage that has been replaced is still the old
        version until it is started again -- so restarting is the last step
        of the update rather than something left for the user to work out.
        """
        download, self._download = self._download, None
        if path is None:
            self._report_failed(download)
            return
        # Before installing rather than before the restart: on Windows
        # installing is what starts the program that closes this one.
        busy = self._busy()
        if busy is not None:
            self._waiting = Path(path)
            self._timer.start()
            self._notices.say(f"{busy} {_WAITS}")
            return
        self._install(Path(path))

    def _report_failed(self, download) -> None:
        if download is not None and download.result is updates.DownloadResult.MISMATCHED:
            self._notices.say(
                "The update that was downloaded is not the file Snipux "
                "published, so it was not installed. Try again, or install "
                "it from the Releases page."
            )
            return
        self._notices.say("Could not download the update. Try again when you are online.")

    def _stop_waiting(self) -> Path:
        path, self._waiting = self._waiting, None
        self._timer.stop()
        return path

    def _install_waiting(self) -> None:
        """Install the update a recording held up, once that is over.

        Not the moment it is: the recording is usually on screen then, in
        the editor, and this was asked for minutes ago. So the overlay, the
        editor and the finished bar all have to be gone too -- picking
        Update again does not wait for those.
        """
        if self._busy() is not None or self._on_screen():
            return
        self._install(self._stop_waiting())

    def _install(self, path: Path) -> None:
        try:
            going_ahead = platform.current.install_update(path)
        except platform.UpdateError as exc:
            # The platform's own sentence: it knows whether this was a full
            # disk or a folder it may not write to, and what to do about it.
            self._notices.say(str(exc))
            return
        if not going_ahead:
            self._notices.say(
                "Could not start the update. Install it from the Releases page."
            )
            return
        self._restart()
