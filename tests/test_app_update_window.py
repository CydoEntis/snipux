"""Updating, as the user sees it: one window, from asking to restarting."""

import pytest
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtTest import QTest

from app_support import (
    FakeCaptureBackend,
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    make_capture_frame,
    make_controller,
    make_transport_state,
    qapp,
)
from snipux import __version__, platform, setup_desktop, updates
from snipux.app.updating import stages
from snipux.app.updating.bar import ProgressBar
from snipux.app.updating.stages import Offer
from snipux.app.updating.window import UpdateWindow
from snipux.capture import BackendRegistry

ASSET = "snipux-setup-99.0.0.exe"


class FakeDownload(QObject):
    progressed = Signal(int, int)
    finished = Signal(object)
    made: list = []

    def __init__(self, url, destination, opener=None, *, sha256=None):
        super().__init__()
        self.result = None
        self.failure = ""
        self.cancelled = False
        FakeDownload.made.append(self)

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True


class FakeCheck(QObject):
    finished = Signal(object)
    made: list = []

    def __init__(self, opener=None, channel=None):
        super().__init__()
        self.failure = ""
        FakeCheck.made.append(self)

    def start(self):
        pass


@pytest.fixture
def controller(make_controller, monkeypatch):
    FakeDownload.made, FakeCheck.made = [], []
    monkeypatch.setattr(updates, "Download", FakeDownload)
    monkeypatch.setattr(updates, "UpdateCheck", FakeCheck)
    monkeypatch.setattr(updates, "remove_old_downloads", lambda temp_dir=None: None)
    monkeypatch.setattr(platform.current, "update_asset_name", lambda version: ASSET)
    controller = make_controller(
        BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
        FakeTransport(make_transport_state()),
    )
    controller.said = []
    monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: controller.said.append(text))
    return controller


@pytest.fixture(autouse=True)
def _download_folders_of_their_own(monkeypatch, tmp_path):
    monkeypatch.setattr(updates, "new_download_dir", lambda temp_dir=None: tmp_path)


def _release():
    return updates.Release(
        version="99.0.0",
        assets={ASSET: "https://example/setup.exe"},
        digests={ASSET: f"sha256:{'ab' * 32}"},
    )


def _found(controller):
    controller.menu.update_action.trigger()
    FakeCheck.made[-1].finished.emit(_release())
    return controller.update_status.window


def _downloading(controller):
    window = _found(controller)
    window.offer_button.click()
    return window


class TestFromTheTrayToTheUpdate:
    def test_checking_opens_the_window_and_no_balloon(self, controller):
        controller.menu.update_action.trigger()

        window = controller.update_status.window
        assert window.isVisible() and window.bar.isVisible()
        assert "Checking" in window.heading.text()
        assert controller.said == []

    def test_what_is_found_is_one_click_away_in_the_same_window(self, controller):
        window = _found(controller)

        assert "99.0.0 is available" in window.heading.text()
        assert FakeDownload.made == [], "nothing is installed without a click"
        window.offer_button.click()
        assert len(FakeDownload.made) == 1
        assert "Downloading" in window.heading.text()

    def test_return_is_that_click(self, controller):
        window = _found(controller)

        QTest.keyClick(window.offer_button, Qt.Key.Key_Return)

        assert len(FakeDownload.made) == 1

    def test_one_found_by_the_daily_check_starts_from_the_tray(self, controller):
        controller.update_checker.on_checked(_release(), quiet=True)
        assert controller.menu.update_action.text() == "Update to 99.0.0"
        assert not controller.update_status.is_open

        controller.menu.update_action.trigger()

        assert len(FakeDownload.made) == 1
        assert controller.update_status.window.heading.text().startswith("Downloading")

    def test_up_to_date_says_so_in_the_window(self, controller):
        controller.menu.update_action.trigger()
        FakeCheck.made[-1].finished.emit(updates.Release(version=__version__))

        window = controller.update_status.window
        assert "up to date" in window.heading.text()
        assert not window.bar.isVisible() and not window.offer_button.isVisible()

    def test_a_second_click_while_checking_is_the_same_check(self, controller):
        # A second answer would land on top of the download the first led to.
        controller.menu.update_action.trigger()
        controller.menu.update_action.trigger()

        assert len(FakeCheck.made) == 1

    def test_asking_during_the_daily_check_gets_its_answer(self, controller):
        controller.update_checker.check(quiet=True)
        controller.menu.update_action.trigger()
        FakeCheck.made[-1].finished.emit(updates.Release(version=__version__))

        assert len(FakeCheck.made) == 1
        assert "up to date" in controller.update_status.window.heading.text()

    def test_it_says_why_a_check_failed(self, controller):
        controller.update_installer.on_menu_item()
        FakeCheck.made[-1].failure = "The moon is in the way."
        FakeCheck.made[-1].finished.emit(None)

        assert controller.update_status.window.detail.text() == "The moon is in the way."

    def test_trying_again_after_a_failed_check(self, controller):
        controller.menu.update_action.trigger()
        FakeCheck.made[-1].finished.emit(None)
        window = controller.update_status.window

        assert window.offer_button.text() == "Try again"
        window.offer_button.click()
        assert len(FakeCheck.made) == 2

    def test_one_to_install_by_hand_opens_the_page(self, controller, monkeypatch):
        opened = []
        monkeypatch.setattr(
            QDesktopServices, "openUrl", lambda url: opened.append(url.toString())
        )
        monkeypatch.setattr(platform.current, "update_asset_name", lambda version: None)

        window = _found(controller)
        window.offer_button.click()

        assert opened == [updates.RELEASES_PAGE_URL]


class TestWhileItDownloads:
    def test_it_says_how_far_along_it_is(self, controller):
        window = _downloading(controller)

        FakeDownload.made[0].progressed.emit(10_000_000, 40_000_000)

        assert window.bar.fraction == 0.25
        assert "25%" in window.detail.text() and "40.0 MB" in window.detail.text()

    def test_the_tray_says_so_and_brings_the_window_back(self, controller):
        window = _downloading(controller)
        assert controller.menu.update_action.text() == "Downloading 99.0.0…"
        window.close()

        controller.menu.update_action.trigger()

        assert window.isVisible() and "Downloading" in window.heading.text()
        assert len(FakeDownload.made) == 1

    def test_hiding_the_window_stops_nothing(self, controller, monkeypatch, tmp_path):
        installed = []
        monkeypatch.setattr(platform.current, "install_update", installed.append)
        window = _downloading(controller)
        window.close_footer_button.click()

        FakeDownload.made[0].finished.emit(str(tmp_path / ASSET))

        assert installed == [tmp_path / ASSET]
        assert "Could not start" in controller.said[-1], "the tray says what went wrong"

    def test_cancelling_leaves_it_to_be_picked_again(self, controller, monkeypatch):
        installed = []
        monkeypatch.setattr(platform.current, "install_update", installed.append)
        window = _downloading(controller)

        window.cancel_button.click()

        cancelled = FakeDownload.made[0]
        assert cancelled.cancelled and "is available" in window.heading.text()
        assert controller.menu.update_action.text() == "Update to 99.0.0"
        window.offer_button.click()
        # The one given up on ends while the next is under way.
        cancelled.progressed.emit(1, 1)
        cancelled.finished.emit("too late")
        assert installed == [] and window.bar.fraction is None
        assert "Downloading" in window.heading.text()

    def test_a_failed_one_can_be_tried_again(self, controller):
        window = _downloading(controller)

        FakeDownload.made[0].finished.emit(None)

        assert controller.menu.update_action.text() == "Update to 99.0.0"
        assert window.offer_button.text() == "Try again"
        window.offer_button.click()
        assert len(FakeDownload.made) == 2


class TestInstalling:
    def test_it_says_so_before_anything_closes(self, controller, monkeypatch, tmp_path):
        window = _downloading(controller)
        seen = []
        monkeypatch.setattr(
            platform.current, "install_update",
            lambda path: seen.append(window.heading.text()) or True,
        )
        monkeypatch.setattr(platform.current, "relaunch_after_update", lambda: None)
        monkeypatch.setattr(controller.update_restart, "_quit", lambda: None)

        FakeDownload.made[0].finished.emit(str(tmp_path / ASSET))

        assert seen == ["Installing Snipux 99.0.0…"]
        assert window.isVisible() and "Restarting" in window.heading.text()
        assert setup_desktop.load_updating_to() == "99.0.0"

    def test_one_that_never_started_is_not_remembered(
        self, controller, monkeypatch, tmp_path
    ):
        def would_not_start():
            raise platform.UpdateError("Windows would not start the update.")

        window = _downloading(controller)
        monkeypatch.setattr(platform.current, "install_update", lambda path: True)
        monkeypatch.setattr(platform.current, "relaunch_after_update", would_not_start)

        FakeDownload.made[0].finished.emit(str(tmp_path / ASSET))

        assert window.detail.text() == "Windows would not start the update."
        assert setup_desktop.load_updating_to() == ""

    def test_it_does_not_count_as_something_still_being_looked_at(self, controller):
        _found(controller)

        assert not controller._is_on_screen()


class TestTheWindow:
    @pytest.fixture
    def window(self, qapp):
        window = UpdateWindow()
        window.show()
        yield window
        window.close()

    def test_escape_closes_it(self, window):
        QTest.keyClick(window, Qt.Key.Key_Escape)

        assert not window.isVisible()

    @pytest.mark.parametrize("stage", [
        stages.checking(), stages.newest(), stages.available("2.0.0"),
        stages.downloading("2.0.0"), stages.download_failed(),
        stages.stopped("No room for it. " * 12, Offer.RETRY),
    ])
    def test_every_word_of_it_fits(self, window, stage):
        window.show_stage(stage)
        window.layout().activate()
        window.body.layout().activate()

        for label in (window.heading, window.detail):
            assert label.height() >= label.heightForWidth(label.width())
        window.grab()

    def test_what_the_release_calls_itself_is_not_markup(self, window):
        window.show_stage(stages.available("<b>2</b>"))

        assert window.heading.textFormat() is Qt.TextFormat.PlainText

    @pytest.mark.parametrize("fraction", [None, 0.0, 0.5, 1.0])
    def test_the_bar_paints_any_share(self, qapp, fraction):
        bar = ProgressBar()
        bar.resize(200, bar.height())
        bar.set_fraction(fraction)

        assert not bar.grab().isNull()

    def test_the_bar_only_moves_while_it_is_seen(self, window):
        window.show_stage(stages.checking())
        assert window.bar._timer.isActive()

        window.close()

        assert not window.bar._timer.isActive()
