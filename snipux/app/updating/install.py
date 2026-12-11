"""Downloading the update a check found, and handing it to the platform."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices

from snipux import __version__, platform, updates
from snipux.app.tray.menu import TrayMenu
from snipux.app.updating import stages, upgrade
from snipux.app.updating.check import UpdateChecker
from snipux.app.updating.stages import Offer
from snipux.app.updating.status import UpdateStatus
from snipux.i18n import tr
from snipux.platform import package

# How often a waiting update looks whether it can go ahead.
_WAIT_MS = 3000


class UpdateInstaller:
    """`busy` says why snipux cannot be replaced just now, or None;
    `on_screen` whether something of it is still being looked at; and
    `restart` hands over to the version that was installed."""

    def __init__(
        self,
        checker: UpdateChecker,
        status: UpdateStatus,
        menu: TrayMenu,
        *,
        busy: Callable[[], str | None],
        on_screen: Callable[[], bool],
        restart: Callable[[], None],
    ):
        self._checker = checker
        self._status = status
        self._menu = menu
        self._busy = busy
        self._on_screen = on_screen
        self._restart = restart
        self._download: updates.Download | None = None
        # pip or pipx, while it updates this copy in place.
        self._upgrade: upgrade.PackageUpgrade | None = None
        # The next step of an update that came while a recording was
        # running, and what looks for the moment it can be taken.
        self._waiting: Callable[[], None] | None = None
        self._timer = QTimer()
        self._timer.setInterval(_WAIT_MS)
        self._timer.timeout.connect(self._install_waiting)

    def on_menu_item(self) -> None:
        """One menu item, which opens the update window and does what its
        own label says: "Check for updates", then "Update to 1.2.0", then
        "Downloading 1.2.0…", which is only the window again.
        """
        self._status.open()
        self._go_on()

    def on_offer(self, offer: Offer) -> None:
        """A button in the update window."""
        if offer is Offer.CANCEL:
            self._cancel()
        elif offer is Offer.PAGE:
            QDesktopServices.openUrl(QUrl(updates.RELEASES_PAGE_URL))
        else:
            self._go_on()

    def _go_on(self) -> None:
        if self._checker.available is not None:
            self.install_available()
        else:
            self._checker.check()

    def install_available(self, opener=None, *, temp_dir: Path | None = None) -> None:
        """Download the release the check found and hand it to the
        platform to apply, or have pip or pipx update this copy in place.

        `opener` and `temp_dir` are passed only by tests, which must reach
        neither the network nor the real temp directory.
        """
        if self._waiting is not None:
            # Asked for again: now, if nothing is in the way of it.
            busy = self._busy()
            if busy is not None:
                self._status.show(stages.waiting(self._version(), busy))
                return
            self._stop_waiting()()
            return
        if self._download is not None or self._upgrade is not None:
            # Two would race to replace the same files.
            return
        self._start_download(opener, temp_dir)

    def _version(self) -> str:
        release = self._checker.available
        return release.version if release is not None else ""

    def _start_download(self, opener, temp_dir: Path | None) -> None:
        """Off the UI thread, for the same reason the check is: this is tens
        of megabytes, and a tray menu frozen for the length of a download
        looks like a crash.

        Only a file the release published a SHA-256 for: what is downloaded
        is run silently, so one that cannot be checked is not fetched at
        all and the user is sent to the Releases page instead.

        A pip or pipx install has no file on the release: its package
        manager updates it in place instead.
        """
        release = self._checker.available
        asset = (
            platform.current.update_asset_name(release.version) if release else None
        )
        url = release.asset(asset) if (release and asset) else None
        if url is None and release and package.upgrade_command():
            self._when_free(self._start_upgrade)
            return
        if url is None:
            # Nothing to install after all -- fall back to asking.
            self._checker.check(opener)
            return

        sha256 = release.sha256(asset)
        if sha256 is None:
            self._status.show(stages.unverifiable(release.version))
            return

        updates.remove_old_downloads(temp_dir)
        destination = updates.new_download_dir(temp_dir) / asset
        self._follow(updates.Download(url, destination, opener, sha256=sha256))

    def _follow(self, download: updates.Download) -> None:
        self._status.show(stages.downloading(self._version()))
        self._menu.show_downloading(self._version())
        # Told which download it is, because one that was cancelled can
        # still have something to say after the next has started.
        download.progressed.connect(
            lambda received, total: self._on_progress(download, received, total)
        )
        download.finished.connect(lambda path: self._on_finished(download, path))
        self._download = download
        download.start()

    def _on_progress(self, download, received: int, total: int) -> None:
        if download is self._download:
            self._status.show_progress(received, total)

    def _on_finished(self, download, path) -> None:
        if download is self._download:
            self.on_downloaded(path)

    def _cancel(self) -> None:
        download, self._download = self._download, None
        if download is None:
            return
        download.cancel()
        self._menu.offer_update(self._version())
        self._status.show(stages.available(self._version()))

    def on_downloaded(self, path) -> None:
        """Apply what was downloaded, and then get out of its way.

        `install_update` returning True means this process is about to be
        replaced -- an installer cannot write over an exe that is still
        running, and an AppImage that has been replaced is still the old
        version until it is started again -- so restarting is the last step
        of the update rather than something left for the user to work out.
        """
        download, self._download = self._download, None
        if self._checker.available is not None:
            self._menu.offer_update(self._version())
        if path is None:
            self._report_failed(download)
            return
        # Before installing rather than before the restart: on Windows
        # installing is what starts the program that closes this one.
        self._when_free(lambda: self._install(Path(path)))

    def _start_upgrade(self) -> None:
        """Only once nothing is busy (`_when_free`), and so as close to the
        restart as it can be: it replaces files this process has yet to
        load, and the editor a recording opens is loaded only then."""
        self._status.show(stages.upgrading(self._version()))
        self._menu.show_upgrading(self._version())
        job = upgrade.PackageUpgrade(package.upgrade_command())
        job.finished.connect(lambda why: self._on_upgraded(job, why))
        self._upgrade = job
        job.start()

    def _on_upgraded(self, job: upgrade.PackageUpgrade, why: str | None) -> None:
        if job is not self._upgrade:
            return
        self._upgrade = None
        self._menu.offer_update(self._version())
        if why is not None:
            self._status.show(stages.upgrade_failed(why, job.by_hand()))
            return
        installed = package.installed_version()
        if installed is not None and not updates.is_newer(installed, __version__):
            # The release is out and PyPI does not have it yet.
            self._status.show(stages.nothing_newer(self._version()))
            return
        self._when_free(self._restart)

    def _when_free(self, then: Callable[[], None]) -> None:
        busy = self._busy()
        if busy is None:
            then()
            return
        self._waiting = then
        self._timer.start()
        self._status.show(stages.waiting(self._version(), busy))

    def _report_failed(self, download) -> None:
        if download is not None and download.result is updates.DownloadResult.MISMATCHED:
            self._status.show(stages.not_the_published_file())
            return
        why = download.failure if download is not None else ""
        self._status.show(stages.download_failed(why))

    def _stop_waiting(self) -> Callable[[], None]:
        then, self._waiting = self._waiting, None
        self._timer.stop()
        return then

    def _install_waiting(self) -> None:
        """Go on with the update a recording held up, once that is over.

        Not the moment it is: the recording is usually on screen then, in
        the editor, and this was asked for minutes ago. So the overlay, the
        editor and the finished bar all have to be gone too -- picking
        Update again does not wait for those.
        """
        if self._busy() is not None or self._on_screen():
            return
        self._stop_waiting()()

    def _install(self, path: Path) -> None:
        self._status.show(stages.installing(self._version()))
        try:
            going_ahead = platform.current.install_update(path)
        except platform.UpdateError as exc:
            self._status.show(stages.stopped(str(exc), Offer.RETRY))
            return
        if not going_ahead:
            self._status.show(stages.stopped(
                tr("Could not start the update. Install it from the Releases page."),
                Offer.PAGE,
            ))
            return
        self._restart()
