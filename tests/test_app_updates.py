import json
import os
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEventLoop
from PySide6.QtNetwork import QLocalServer

from app_support import (
    FakeCaptureBackend,
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _never_look_for_updates,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    make_capture_frame,
    make_controller,
    make_transport_state,
    qapp,
)
from snipux import __version__, platform, setup_desktop, updates
from snipux.app import commands
from snipux.app.commands import main
from snipux.app.local_socket import QLocalSocketTransport
from snipux.app.update_command import run_update
from snipux.app.updating import arrival, stages
from snipux.app.updating.status import UpdateStatus
from snipux.capture import BackendRegistry
from snipux.platform import package
from snipux.resultcard import ResultCard


class TestTheUpdateCommand:
    """`snipux --update` where Snipux cannot replace itself: it says how."""

    def test_a_pip_install_is_told_to_download_the_installer(self, monkeypatch, capsys):
        monkeypatch.setattr(package, "is_source_checkout", lambda: False)

        assert run_update() == 1
        assert "no longer updates through pip" in capsys.readouterr().out

    def test_a_frozen_build_says_why(self, monkeypatch, capsys):
        monkeypatch.setattr(sys, "frozen", True, raising=False)

        assert run_update() == 1
        assert "cannot update itself" in capsys.readouterr().out

    def test_an_appimage_is_told_to_download_an_appimage(self, monkeypatch, capsys):
        # There are three standalone builds now and each is replaced
        # differently. $APPIMAGE is AppRun's own marker, the same one
        # find_console_script() reads, and a Linux user sent after
        # snipux.exe has been told to do something impossible.
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setenv("APPIMAGE", "/home/someone/Snipux-1.0.0-x86_64.AppImage")

        assert run_update() == 1
        out = capsys.readouterr().out
        assert "AppImage" in out
        assert "snipux.exe" not in out

    def test_a_frozen_linux_build_is_told_about_the_deb(self, monkeypatch, capsys):
        # Frozen on Linux with no $APPIMAGE is the .deb -- the one route
        # that has a package manager to hand the new file to.
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.delenv("APPIMAGE", raising=False)

        assert run_update() == 1
        out = capsys.readouterr().out
        assert ".deb" in out
        assert "snipux.exe" not in out

    def test_a_frozen_windows_build_is_still_told_about_the_exe(self, monkeypatch, capsys):
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.delenv("APPIMAGE", raising=False)

        assert run_update() == 1
        assert "snipux.exe" in capsys.readouterr().out


class TestTheUpdateCommandFromAnAppImage:
    """`snipux --update` from an AppImage that can replace itself does what
    the tray's Update item does. The platform, both requests and the
    download folder are fakes: no network, no AppImage.
    """

    ASSET = "Snipux-99.0.0-x86_64.AppImage"
    URL = "https://example/Snipux-99.0.0-x86_64.AppImage"
    BODY = b"the published AppImage"

    @pytest.fixture
    def appimage(self, monkeypatch):
        """A platform that says this is a replaceable AppImage, recording
        what it is asked to install."""
        installed = []
        monkeypatch.setattr(platform, "is_linux", lambda: True)
        monkeypatch.setattr(
            platform.current, "update_asset_name",
            lambda version: f"Snipux-{version}-x86_64.AppImage",
        )
        monkeypatch.setattr(
            platform.current, "install_update",
            lambda path: installed.append(Path(path).read_bytes()) or True,
        )
        monkeypatch.setattr(
            platform.current, "manual_update_hint", lambda version: "Do it by hand."
        )
        return installed

    def _opener(self, *, version="99.0.0", body=None, digest=None, assets=True):
        import hashlib

        body = self.BODY if body is None else body
        if digest is None:
            digest = "sha256:" + hashlib.sha256(self.BODY).hexdigest()
        release = {"tag_name": f"v{version}", "assets": []}
        if assets:
            release["assets"].append(
                {"name": self.ASSET, "browser_download_url": self.URL, "digest": digest}
            )
        asked = []

        def opener(url):
            asked.append(url)
            if url == updates.LATEST_RELEASE_URL:
                return json.dumps(release).encode()
            return body

        return opener, asked

    def test_it_downloads_checks_and_installs(self, appimage, tmp_path, capsys):
        opener, asked = self._opener()

        assert run_update(opener=opener, temp_dir=tmp_path) == 0

        assert asked == [updates.LATEST_RELEASE_URL, self.URL]
        assert appimage == [self.BODY]
        out = capsys.readouterr().out
        assert "Updated to Snipux 99.0.0" in out
        # It replaced a file; the snipux in the tray is still the old one.
        assert "Quit Snipux from the tray" in out

    def test_a_file_that_is_not_the_published_one_is_not_installed(
        self, appimage, tmp_path, capsys
    ):
        opener, _asked = self._opener(body=b"something else entirely")

        assert run_update(opener=opener, temp_dir=tmp_path) == 1

        assert appimage == []
        assert "not the file Snipux published" in capsys.readouterr().out
        # Never written anywhere, not even to the download folder.
        assert list(tmp_path.rglob("*.AppImage*")) == []

    def test_a_release_with_no_digest_is_not_downloaded(self, appimage, tmp_path, capsys):
        opener, asked = self._opener(digest="")

        assert run_update(opener=opener, temp_dir=tmp_path) == 1

        assert asked == [updates.LATEST_RELEASE_URL]
        assert appimage == []
        assert "cannot be verified" in capsys.readouterr().out

    def test_offline_says_so(self, appimage, tmp_path, capsys):
        def offline(url):
            raise OSError("Network is unreachable")

        assert run_update(opener=offline, temp_dir=tmp_path) == 1

        assert appimage == []
        assert "Try again when you are online" in capsys.readouterr().out

    def test_a_download_that_fails_says_so(self, appimage, tmp_path, capsys):
        opener, _asked = self._opener()

        def cut_off(url):
            if url == updates.LATEST_RELEASE_URL:
                return opener(url)
            raise OSError("Connection reset by peer")

        assert run_update(opener=cut_off, temp_dir=tmp_path) == 1

        assert appimage == []
        assert "Could not download the update" in capsys.readouterr().out

    def test_already_newest_downloads_nothing(self, appimage, tmp_path, capsys):
        opener, asked = self._opener(version=__version__)

        assert run_update(opener=opener, temp_dir=tmp_path) == 0

        assert asked == [updates.LATEST_RELEASE_URL]
        assert "is the newest version" in capsys.readouterr().out

    def test_a_release_without_this_machines_appimage_says_how_instead(
        self, appimage, tmp_path, capsys
    ):
        opener, asked = self._opener(assets=False)

        assert run_update(opener=opener, temp_dir=tmp_path) == 1

        assert asked == [updates.LATEST_RELEASE_URL]
        out = capsys.readouterr().out
        assert "no AppImage for this machine" in out and "Do it by hand." in out

    def test_a_disk_that_refuses_is_reported_in_the_platforms_words(
        self, appimage, monkeypatch, tmp_path, capsys
    ):
        opener, _asked = self._opener()

        def full(path):
            raise platform.UpdateError("Not enough free space. Free some.")

        monkeypatch.setattr(platform.current, "install_update", full)

        assert run_update(opener=opener, temp_dir=tmp_path) == 1
        assert "Not enough free space. Free some." in capsys.readouterr().out

    def test_the_flag_reaches_it(self, monkeypatch):
        seen = []
        monkeypatch.setattr(commands, "run_update", lambda: seen.append(1) or 0)

        assert main(["--update"]) == 0

        assert seen == [1]

    def test_it_is_exclusive_with_the_other_actions(self, capsys):
        # Every action is mutually exclusive; --update joining them must
        # not quietly become the exception.
        with pytest.raises(SystemExit):
            main(["--update", "--setup"])


class TestCheckingForUpdates:
    """Nothing checks on a timer or at startup -- this only ever runs
    because someone picked it from the tray. Before it existed there was no
    way to learn a release had happened short of visiting the repository,
    which is how everyone on 1.0.0 would have stayed there.
    """

    def _controller(self, make_controller, monkeypatch):
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )
        said = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))
        return controller, said

    def _answer(self, controller, said, latest):
        """Drive the reply the worker thread would deliver, without one.

        `latest` is a version string for brevity; the handler takes the
        whole release, because what it does next depends on which file that
        release carries for this build.
        """
        release = updates.Release(version=latest) if latest is not None else None
        controller.update_checker.on_checked(release)
        return said[-1]

    def test_a_source_folder_is_told_how_to_get_it(self, make_controller, monkeypatch):
        controller, said = self._controller(make_controller, monkeypatch)
        monkeypatch.setattr(package, "is_source_checkout", lambda: True)

        message = self._answer(controller, said, "99.0.0")

        assert "99.0.0" in message
        assert "git pull" in message

    def test_a_frozen_build_is_sent_to_the_releases_page(self, make_controller, monkeypatch):
        # pip cannot upgrade an exe, an AppImage or a .deb, so telling that
        # user to run `snipux --update` would be useless -- the same split
        # run_update already makes.
        controller, said = self._controller(make_controller, monkeypatch)
        monkeypatch.setattr(sys, "frozen", True, raising=False)

        message = self._answer(controller, said, "99.0.0")

        assert "Releases" in message
        assert "--update" not in message

    def test_being_up_to_date_says_so(self, make_controller, monkeypatch):
        controller, said = self._controller(make_controller, monkeypatch)

        message = self._answer(controller, said, __version__)

        assert __version__ in message
        assert "newest" in message

    def test_an_older_release_is_not_reported_as_an_update(self, make_controller, monkeypatch):
        controller, said = self._controller(make_controller, monkeypatch)

        message = self._answer(controller, said, "0.0.1")

        assert "newest" in message

    def test_a_check_that_could_not_run_says_that_instead(self, make_controller, monkeypatch):
        controller, said = self._controller(make_controller, monkeypatch)

        message = self._answer(controller, said, None)

        assert "Could not check" in message

    def test_a_real_check_reaches_the_tray(self, make_controller, monkeypatch):
        """The real worker, not a fake one: up to 1.2.1 the worker sent a
        version string while the handler read `.version` off it, so every
        check that reached GitHub died silently after "Checking for
        updates...". Each half passed its own tests."""
        from PySide6.QtCore import QCoreApplication, QEventLoop

        controller, said = self._controller(make_controller, monkeypatch)
        payload = json.dumps({"tag_name": f"v{__version__}", "assets": []}).encode()

        controller.update_checker.check(opener=lambda _url: payload)
        # A deadline and not a count: a busy machine can go through any
        # number of turns before it gives the worker its first.
        deadline = time.monotonic() + 10
        while len(said) < 2 and time.monotonic() < deadline:
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 10)
            time.sleep(0.005)

        assert said[0].startswith("Checking")
        assert len(said) == 2 and "newest" in said[1]

    def test_the_tray_item_is_wired_to_it(self, make_controller, monkeypatch):
        controller, _said = self._controller(make_controller, monkeypatch)
        action = getattr(controller.menu, "update_action", None)
        if action is None:
            # No system tray on this machine, so there is no menu at all --
            # the same condition every other tray test here skips on.
            pytest.skip("no system tray, so no menu to click")
        # The menu connected the bound method when it was built, so
        # replacing the attribute now would not intercept it -- what proves
        # the wiring is that triggering the action gets as far as saying it
        # is checking.
        started = []

        class FakeCheck:
            class finished:
                @staticmethod
                def connect(_slot):
                    pass

            def __init__(self, opener=None, channel=None):
                started.append(opener)

            def start(self):
                pass

        monkeypatch.setattr(updates, "UpdateCheck", FakeCheck)

        action.trigger()

        assert started, "the tray item did not reach check_for_updates"
        assert controller.update_status.window.heading.text().startswith("Checking")

    def test_the_check_never_reaches_the_network_here(self, make_controller, monkeypatch):
        """The injected opener is the whole point: a test that asked GitHub
        would answer differently on every run and fail without a
        connection."""
        controller, said = self._controller(make_controller, monkeypatch)
        started = []

        class FakeCheck:
            def __init__(self, opener=None, channel=None):
                started.append(opener)

            finished = None

            def start(self):
                pass

        # The real UpdateCheck starts a thread; what this test is about is
        # that the opener it was handed is the one that would reach the
        # network, never the module's own.
        class _Signal:
            @staticmethod
            def connect(_slot):
                pass

        FakeCheck.finished = _Signal()
        monkeypatch.setattr(updates, "UpdateCheck", FakeCheck)
        sentinel = lambda _url: b"{}"

        controller.update_checker.check(opener=sentinel)

        assert started == [sentinel]
        assert said[0].startswith("Checking")


class TestTheQuietCheck:
    """When Snipux starts, and every few hours while it runs."""

    @pytest.fixture
    def controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )

    @pytest.fixture
    def said(self, controller, monkeypatch):
        said = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))
        return said

    @pytest.fixture
    def started(self, monkeypatch):
        started = []

        class FakeCheck:
            class finished:
                @staticmethod
                def connect(_slot):
                    pass

            failure = ""

            def __init__(self, opener=None, channel=None):
                started.append(channel)

            def start(self):
                pass

        monkeypatch.setattr(updates, "UpdateCheck", FakeCheck)
        monkeypatch.setattr(updates, "remove_old_downloads", lambda temp_dir=None: None)
        monkeypatch.setattr(setup_desktop, "load_check_updates", lambda cd=None: True)
        return started

    def test_it_looks_at_the_start_and_goes_on_looking(self, controller, started):
        controller.look_for_updates()

        assert len(started) == 1
        assert controller.update_checker._timer.isActive()

    def test_it_looks_again_after_hours_and_not_before(self, controller, started, monkeypatch):
        controller.look_for_updates()
        controller.update_checker.on_checked(updates.Release(version=__version__), quiet=True)
        now = time.time()

        monkeypatch.setattr(time, "time", lambda: now + 60 * 60)
        controller.update_checker._look_if_due()
        assert len(started) == 1

        monkeypatch.setattr(time, "time", lambda: now + 5 * 60 * 60)
        controller.update_checker._look_if_due()
        assert len(started) == 2

    def test_switched_off_it_asks_nobody(self, controller, started, monkeypatch):
        monkeypatch.setattr(setup_desktop, "load_check_updates", lambda cd=None: False)

        controller.look_for_updates()
        assert started == []

        controller.update_checker.check()
        assert len(started) == 1

    def test_it_leaves_an_update_under_way_alone(self, controller, started):
        controller.update_status.note(stages.downloading("99.0.0"))

        assert controller.update_checker.look() is False
        assert started == []

    def test_another_channel_is_asked_about_at_once(self, controller, started):
        controller.update_checker.available = updates.Release(version="99.0.0")

        controller._on_settings_saved("update_channel")

        assert controller.update_checker.available is None
        assert len(started) == 1

    def test_it_says_nothing_when_there_is_nothing_to_say(self, controller, said):
        controller.update_checker.on_checked(updates.Release(version=__version__), quiet=True)
        controller.update_checker.on_checked(None, quiet=True)

        assert said == []
        assert "Last checked at" in controller.update_status.standing.note

    def test_a_new_version_is_told_of_once_a_day(self, controller, said):
        release = updates.Release(version="99.0.0")

        controller.update_checker.on_checked(release, quiet=True)
        controller.update_checker.on_checked(release, quiet=True)
        assert len(said) == 1 and "99.0.0" in said[0]

        controller.update_checker.on_checked(updates.Release(version="99.1.0"), quiet=True)
        assert len(said) == 2

    def test_it_is_told_of_on_a_card(self, controller, said, monkeypatch):
        shown, updating = [], []
        monkeypatch.setattr(
            controller.cards, "show",
            lambda content, near=None, always=False: shown.append((content, always)) or object(),
        )
        monkeypatch.setattr(
            controller.update_installer, "on_menu_item", lambda: updating.append(1)
        )

        controller.update_checker.on_checked(updates.Release(version="99.0.0"), quiet=True)

        content, always = shown[0]
        assert always and "99.0.0" in content.detail and said == []
        assert [action.label for action in content.actions] == ["Update now", "Later"]
        card = ResultCard(content)
        content.actions[0].run(card)
        assert updating == [1]


class TestAFilePublishedAgain:
    """A second nightly of a day replaces the first, under the same names."""

    def _mismatch(self, make_controller, monkeypatch, published):
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )
        checker, installer = controller.update_checker, controller.update_installer
        started = []

        def ask_again(then):
            checker.available = published
            then()

        class Mismatched:
            result = updates.DownloadResult.MISMATCHED

        def start(_opener, _temp_dir):
            started.append(checker.available)
            installer._download = Mismatched()

        monkeypatch.setattr(checker, "ask_again", ask_again)
        monkeypatch.setattr(installer, "_start_download", start)
        checker.available = _release("a")
        installer._download = Mismatched()
        installer.on_downloaded(None)
        return controller, started

    def test_what_is_published_now_is_fetched(self, make_controller, monkeypatch):
        again = _release("b")
        controller, started = self._mismatch(make_controller, monkeypatch, again)

        assert started == [again]

    def test_only_once(self, make_controller, monkeypatch):
        controller, started = self._mismatch(make_controller, monkeypatch, _release("b"))

        controller.update_installer.on_downloaded(None)

        assert len(started) == 1
        assert controller.update_status.standing.heading == "Could not update"
        # Trying again asks first.
        assert controller.update_checker.available is None

    def test_the_same_file_is_not_fetched_again(self, make_controller, monkeypatch):
        controller, started = self._mismatch(make_controller, monkeypatch, _release("a"))

        assert started == []
        assert controller.update_status.standing.heading == "Could not update"


def _release(digest):
    return updates.Release(version="99.0.0", digests={"snipux.exe": f"sha256:{digest * 64}"})


class TestOneClickUpdate:
    """The tray item is a check until a check has found something, and an
    install after that -- its label says which.
    """

    RELEASE = None  # set per test

    def _controller(self, make_controller, monkeypatch, *, asset=None, url=None):
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )
        said = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))
        monkeypatch.setattr(
            platform.current, "update_asset_name", lambda version: asset
        )
        assets = {asset: url} if asset and url else {}
        release = updates.Release(version="99.0.0", assets=assets)
        return controller, said, release

    def test_a_build_that_can_update_itself_is_offered_the_install(
        self, make_controller, monkeypatch
    ):
        controller, said, release = self._controller(
            make_controller, monkeypatch,
            asset="snipux-setup-99.0.0.exe", url="https://example/setup.exe",
        )

        controller.update_checker.on_checked(release)

        assert "pick Update in the tray menu" in said[0]
        if controller.menu.update_action is not None:
            assert controller.menu.update_action.text() == "Update to 99.0.0"

    def test_a_build_that_cannot_is_told_where_to_go_instead(
        self, make_controller, monkeypatch
    ):
        # A .deb needs root, so the honest answer for it is the page.
        controller, said, release = self._controller(make_controller, monkeypatch)

        controller.update_checker.on_checked(release)

        assert any(how in said[0] for how in ("--update", "Releases page", "git pull"))

    def test_the_menu_item_installs_once_something_is_found(
        self, make_controller, monkeypatch
    ):
        controller, _said, release = self._controller(
            make_controller, monkeypatch,
            asset="snipux-setup-99.0.0.exe", url="https://example/setup.exe",
        )
        controller.update_checker.on_checked(release)
        asked = []
        monkeypatch.setattr(
            controller.update_installer, "install_available", lambda: asked.append(1)
        )

        controller.update_installer.on_menu_item()

        assert asked == [1]

    SHA256 = "ab" * 32

    def _downloads(self, monkeypatch):
        """Stands in for the download thread, and records what it was
        asked to fetch and where to."""
        asked = []

        class Signal:
            @staticmethod
            def connect(_slot):
                pass

        class FakeDownload:
            progressed = Signal
            finished = Signal
            result = None

            def __init__(self, url, destination, opener=None, *, sha256=None):
                asked.append((url, destination, sha256))

            def start(self):
                pass

        monkeypatch.setattr(updates, "Download", FakeDownload)
        return asked

    def test_the_download_is_checked_against_the_published_sha256(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _said, release = self._controller(
            make_controller, monkeypatch,
            asset="snipux-setup-99.0.0.exe", url="https://example/setup.exe",
        )
        release.digests["snipux-setup-99.0.0.exe"] = f"sha256:{self.SHA256}"
        controller.update_checker.available = release
        asked = self._downloads(monkeypatch)

        controller.update_installer.install_available(temp_dir=tmp_path)

        assert [(url, sha256) for url, _destination, sha256 in asked] == [
            ("https://example/setup.exe", self.SHA256)
        ]

    def test_it_downloads_into_a_fresh_folder_not_a_guessable_path(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _said, release = self._controller(
            make_controller, monkeypatch,
            asset="snipux-setup-99.0.0.exe", url="https://example/setup.exe",
        )
        release.digests["snipux-setup-99.0.0.exe"] = f"sha256:{self.SHA256}"
        controller.update_checker.available = release
        asked = self._downloads(monkeypatch)
        left_behind = tmp_path / "snipux-setup-98.0.0.exe"
        left_behind.write_bytes(b"the last update's installer")

        controller.update_installer.install_available(temp_dir=tmp_path)

        destination = asked[0][1]
        assert destination.name == "snipux-setup-99.0.0.exe"
        assert destination.parent != tmp_path
        assert destination.parent.parent == tmp_path
        assert not left_behind.exists()

    def test_a_release_with_no_digest_is_not_downloaded(
        self, make_controller, monkeypatch, tmp_path
    ):
        # It would be run silently, and there is nothing to check it against.
        controller, said, release = self._controller(
            make_controller, monkeypatch,
            asset="snipux-setup-99.0.0.exe", url="https://example/setup.exe",
        )
        controller.update_checker.available = release
        asked = self._downloads(monkeypatch)
        temp_dir = tmp_path / "temp"
        temp_dir.mkdir()

        controller.update_installer.install_available(temp_dir=temp_dir)

        assert asked == []
        assert "cannot be verified" in said[-1] and "Releases page" in said[-1]
        assert list(temp_dir.iterdir()) == []

    def test_a_download_that_is_not_the_published_file_is_not_run(
        self, make_controller, monkeypatch
    ):
        controller, said, _release = self._controller(make_controller, monkeypatch)
        ran = []
        monkeypatch.setattr(
            platform.current, "install_update", lambda path: ran.append(path) or True
        )
        quit_calls = []
        monkeypatch.setattr(controller.update_restart, "_quit", lambda: quit_calls.append(1))

        class Mismatched:
            result = updates.DownloadResult.MISMATCHED

        controller.update_installer._download = Mismatched()
        controller.update_installer.on_downloaded(None)

        assert ran == [] and quit_calls == []
        assert "not the file Snipux published" in said[-1]

    def test_downloading_hands_the_file_to_the_platform(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, said, release = self._controller(
            make_controller, monkeypatch,
            asset="snipux-setup-99.0.0.exe", url="https://example/setup.exe",
        )
        controller.update_checker.available = release
        applied = []
        monkeypatch.setattr(
            platform.current, "install_update",
            lambda path: applied.append(path) or True,
        )
        monkeypatch.setattr(controller.update_restart, "_quit", lambda: None)

        controller.update_installer.on_downloaded(str(tmp_path / "setup.exe"))

        assert applied == [tmp_path / "setup.exe"]

    def test_applying_it_quits_so_the_installer_can_replace_the_exe(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _said, _release = self._controller(make_controller, monkeypatch)
        monkeypatch.setattr(platform.current, "install_update", lambda path: True)
        quit_calls = []
        monkeypatch.setattr(controller.update_restart, "_quit", lambda: quit_calls.append(1))

        controller.update_installer.on_downloaded(str(tmp_path / "setup.exe"))

        assert quit_calls == [1], "an installer cannot write over a running exe"

    def test_a_failed_download_says_so_and_stays_running(
        self, make_controller, monkeypatch
    ):
        controller, said, _release = self._controller(make_controller, monkeypatch)
        quit_calls = []
        monkeypatch.setattr(controller.update_restart, "_quit", lambda: quit_calls.append(1))

        controller.update_installer.on_downloaded(None)

        assert "Could not download" in said[-1]
        assert quit_calls == []

    def test_a_platform_that_refuses_leaves_snipux_alone(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, said, _release = self._controller(make_controller, monkeypatch)
        monkeypatch.setattr(platform.current, "install_update", lambda path: False)
        quit_calls = []
        monkeypatch.setattr(controller.update_restart, "_quit", lambda: quit_calls.append(1))

        controller.update_installer.on_downloaded(str(tmp_path / "setup.exe"))

        assert "Could not start the update" in said[-1]
        assert quit_calls == [], "nothing was replaced, so nothing should close"

    def test_a_platform_that_says_why_is_quoted(
        self, make_controller, monkeypatch, tmp_path
    ):
        # A full disk and a read-only folder need different things done
        # about them, and only the platform knows which this was.
        controller, said, _release = self._controller(make_controller, monkeypatch)

        def full(path):
            raise platform.UpdateError("There is not enough free space. Free some.")

        monkeypatch.setattr(platform.current, "install_update", full)
        quit_calls = []
        monkeypatch.setattr(controller.update_restart, "_quit", lambda: quit_calls.append(1))

        controller.update_installer.on_downloaded(str(tmp_path / "Snipux.AppImage"))

        assert said[-1] == "There is not enough free space. Free some."
        assert quit_calls == []

    def test_a_second_click_does_not_start_a_second_download(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _said, release = self._controller(
            make_controller, monkeypatch,
            asset="Snipux-99.0.0-x86_64.AppImage", url="https://example/a.AppImage",
        )
        controller.update_checker.available = release
        controller.update_installer._download = object()   # one already on its way
        asked = []
        temp_dir = tmp_path / "temp"
        temp_dir.mkdir()

        controller.update_installer.install_available(
            opener=lambda url: asked.append(url) or b"", temp_dir=temp_dir
        )

        assert asked == []
        assert list(temp_dir.iterdir()) == []

    def test_a_build_that_cannot_is_told_how_in_its_own_terms(
        self, make_controller, monkeypatch
    ):
        controller, said, release = self._controller(make_controller, monkeypatch)
        monkeypatch.setattr(
            platform.current, "manual_update_hint",
            lambda version: f"Run `pipx upgrade snipux` for {version}.",
        )

        controller.update_checker.on_checked(release)

        assert said[0] == (
            "Snipux 99.0.0 is available. Run `pipx upgrade snipux` for 99.0.0."
        )


class TestRestartingIntoTheUpdate:
    """An AppImage is replaced while it runs, so the last step is this
    process handing over to the new file -- and never two at once.
    """

    def _installed(self, make_controller, monkeypatch, *, relaunched):
        state = make_transport_state()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(state),
        )
        events = []
        monkeypatch.setattr(controller.notices, "say", lambda m: events.append(("said", m)))
        monkeypatch.setattr(controller.update_restart, "_quit", lambda: events.append(("quit",)))
        monkeypatch.setattr(platform.current, "install_update", lambda path: True)
        monkeypatch.setattr(
            controller._transport, "release", lambda: events.append(("released",))
        )

        def relaunch():
            events.append(("relaunched",))
            return relaunched

        monkeypatch.setattr(platform.current, "relaunch_after_update", relaunch)
        controller.update_checker.available = updates.Release(version="99.0.0")
        return controller, events

    def test_it_stops_listening_before_the_new_one_starts(
        self, make_controller, monkeypatch, tmp_path
    ):
        # The other order ends with nothing running: the new snipux finds
        # this one answering, hands it a request and exits, and this one
        # quits a moment later.
        controller, events = self._installed(make_controller, monkeypatch, relaunched=True)

        controller.update_installer.on_downloaded(str(tmp_path / "Snipux.AppImage"))

        assert events == [
            ("released",),
            ("relaunched",),
            ("said", "Updated to Snipux 99.0.0, restarting…"),
            ("quit",),
        ]

    def test_an_editor_kept_open_leaves_this_one_listening(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, events = self._installed(make_controller, monkeypatch, relaunched=True)

        class KeptOpen:
            def isVisible(self):
                return True

            def close(self):
                return False

        monkeypatch.setattr(controller.editors, "window", KeptOpen())

        controller.update_restart.restart()
        controller.editors.window = None

        assert [event[0] for event in events] == ["said"]
        assert "Quit Snipux" in events[0][1]

    def test_an_installer_that_restarts_snipux_itself_is_left_to(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, events = self._installed(make_controller, monkeypatch, relaunched=None)

        controller.update_installer.on_downloaded(str(tmp_path / "setup.exe"))

        assert events[-2:] == [("said", "Updating Snipux…"), ("quit",)]

    def test_one_that_will_not_start_leaves_this_one_running_and_listening(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, events = self._installed(make_controller, monkeypatch, relaunched=False)
        reclaimed = []
        monkeypatch.setattr(
            controller._transport, "try_claim", lambda: reclaimed.append("claim") or True
        )
        monkeypatch.setattr(
            controller._transport, "listen", lambda *callbacks: reclaimed.append(callbacks)
        )

        controller.update_installer.on_downloaded(str(tmp_path / "Snipux.AppImage"))

        assert ("quit",) not in events
        assert reclaimed[0] == "claim"
        # Answering the shortcut again, with the same handlers as before.
        assert reclaimed[1] == (
            controller.start_capture, controller.open_settings,
            controller.open_path, controller.open_editor,
            controller.toggle_history, controller.quit,
            controller.start_recording_capture, controller.use_tool,
            controller.copy_path, controller.ask_for_snip,
        )
        said = events[-1][1]
        assert "99.0.0 is installed" in said and "Quit Snipux" in said
        # The update is done; the menu must not offer to install it again.
        assert controller.update_checker.available is None

    def test_an_update_that_would_not_start_leaves_this_one_listening(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, events = self._installed(make_controller, monkeypatch, relaunched=None)

        def would_not_start():
            raise platform.UpdateError("Windows would not start the update.")

        monkeypatch.setattr(platform.current, "relaunch_after_update", would_not_start)
        listening = []
        monkeypatch.setattr(controller._transport, "try_claim", lambda: True)
        monkeypatch.setattr(
            controller._transport, "listen", lambda *callbacks: listening.append(1)
        )

        controller.update_installer.on_downloaded(str(tmp_path / "snipux.exe"))

        assert events[-1] == ("said", "Windows would not start the update.")
        assert ("quit",) not in events and listening == [1]
        # Nothing was installed, so it is still there to pick.
        assert controller.update_checker.available is not None

    def test_what_is_said_about_a_window_kept_open_is_the_platforms(
        self, make_controller, monkeypatch
    ):
        controller, events = self._installed(make_controller, monkeypatch, relaunched=None)

        class KeptOpen:
            def isVisible(self):
                return True

            def close(self):
                return False

        monkeypatch.setattr(controller.editors, "window", KeptOpen())
        monkeypatch.setattr(
            platform.current, "update_kept_waiting", lambda version: f"{version} waits."
        )

        controller.update_restart.restart()
        controller.editors.window = None

        assert events == [("said", "99.0.0 waits.")]

    def test_releasing_the_real_socket_lets_the_next_launch_claim_it(self, qapp):
        name = f"snipux-test-release-{os.getpid()}-{id(self)}"
        old = QLocalSocketTransport(name)
        assert old.try_claim()
        try:
            assert not QLocalSocketTransport(name).try_claim()

            old.release()

            new = QLocalSocketTransport(name)
            try:
                assert new.try_claim(), "the released name must be free to claim"
            finally:
                new.release()
        finally:
            old.release()
            QLocalServer.removeServer(name)

    def test_releasing_twice_is_harmless(self, qapp):
        transport = QLocalSocketTransport(f"snipux-test-release-twice-{os.getpid()}")

        transport.release()
        transport.release()


class TestComingUpAfterAnUpdate:
    @pytest.fixture
    def later(self, monkeypatch):
        """What is put off until the updater has ended."""
        calls = []
        monkeypatch.setattr(
            arrival.QTimer, "singleShot", lambda _ms, call: calls.append(call)
        )
        return calls

    @pytest.fixture
    def status(self, qapp):
        status = UpdateStatus(None)
        yield status
        if status.window is not None:
            status.window.close()

    def test_the_first_start_says_so_and_clears_the_download(
        self, monkeypatch, later, status
    ):
        removed = []
        monkeypatch.setattr(platform.current, "confirm_update", lambda: True)
        monkeypatch.setattr(updates, "remove_old_downloads", lambda: removed.append(1))

        arrival.confirm(status)

        assert status.is_open and __version__ in status.window.detail.text()
        assert removed == [], "what installed it is still running from there"
        for call in later:
            call()
        assert removed == [1]

    def test_so_does_one_the_installer_or_an_appimage_started(
        self, monkeypatch, later, status
    ):
        # Neither leaves anything for the platform to confirm.
        monkeypatch.setattr(platform.current, "confirm_update", lambda: False)
        setup_desktop.save_updating_to(__version__)

        arrival.confirm(status)

        assert status.is_open
        assert setup_desktop.load_updating_to() == "", "and only the first time"

    def test_the_old_version_coming_back_claims_nothing(
        self, monkeypatch, later, status
    ):
        monkeypatch.setattr(platform.current, "confirm_update", lambda: False)
        setup_desktop.save_updating_to("99.0.0")

        arrival.confirm(status)

        assert not status.is_open
        assert setup_desktop.load_updating_to() == ""

    def test_every_other_start_says_nothing(self, monkeypatch, later, status):
        monkeypatch.setattr(platform.current, "confirm_update", lambda: False)

        arrival.confirm(status)

        assert not status.is_open and later == []

    def test_no_platform_has_one_to_confirm_by_default(self):
        assert platform.Platform.confirm_update(object()) is False
