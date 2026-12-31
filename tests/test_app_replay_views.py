"""What Instant replay shows: the tray's ring and menu, its Settings, the
chooser bar, the saved card, and tidying old saves. Nothing records."""

import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from app_support import (  # noqa: F401 - fixtures act where imported
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    make_controller,
    make_transport_state,
)
from snipux import platform, setup_desktop
from snipux.capture import BackendRegistry
from snipux.app.replay import InstantReplay
from snipux.app.replay.card import ReplayCard
from snipux.app.replay.landing import remember_saved
from snipux.app.replay.tidying import ReplayTidying
from snipux.app.tray.icon import TrayIcon
from snipux.app.tray.menu import TrayMenu
from snipux.flowbars import ReplayBar
from snipux.replay.saved import summary, tidy
from snipux.settings.pages.recording import RecordingPage
from snipux.settings.writer import Writer


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


class TestTheTray:
    def test_the_ring_shows_while_it_buffers(self):
        tray = TrayIcon()
        idle = tray.qt.icon().cacheKey()

        tray.show_buffering(True)

        assert tray.qt.icon().cacheKey() != idle
        assert "Instant replay is on" in tray.qt.toolTip()
        tray.show_buffering(False)
        assert tray.qt.toolTip() == ""

    def test_a_recording_dot_wins_and_the_ring_comes_back(self):
        tray = TrayIcon()
        tray.show_buffering(True)
        ring = tray.qt.icon().cacheKey()

        tray.show_recording()
        assert tray.qt.icon().cacheKey() != ring
        tray.show_idle()

        assert tray.is_buffering
        assert "Instant replay is on" in tray.qt.toolTip()

    def test_the_menu_says_so_and_offers_to_turn_it_off(self):
        menu = TrayMenu()

        menu.show_replay(True, "30 min")

        assert menu.replay.title() == "Instant replay: on"
        assert menu.replay_status.text() == "On, keeping the last 30 min"
        assert menu.replay_toggle_action.text() == "Turn off and delete the buffer"
        assert menu.replay_save_action.isEnabled()
        assert menu.replay_folder_action.text() == "Open replays folder"

    def test_off_it_offers_to_turn_it_on(self):
        menu = TrayMenu()

        assert menu.replay_toggle_action.text() == "Turn on"
        assert not menu.replay_save_action.isEnabled()


class _Buffering:
    def __init__(self):
        self.is_on = False
        self.calls = []

    def stop(self):
        self.calls.append("stop")
        self.is_on = False


class TestTheFeature:
    def _replay(self):
        replay = InstantReplay(
            lambda: None, TrayIcon(), TrayMenu(), SimpleNamespace(warn=print, say=print),
            None, None, SimpleNamespace(available=lambda: False), None, None,
        )
        replay.buffering = _Buffering()
        replay.saving.cancel = lambda: replay.buffering.calls.append("cancel")
        return replay

    def test_quitting_stops_and_deletes_the_buffer(self):
        replay = self._replay()

        replay.shut_down()

        assert replay.buffering.calls == ["cancel", "stop"]

    def test_only_its_own_settings_restart_it(self):
        replay = self._replay()
        restarted = []
        replay.buffering.apply_settings = lambda: restarted.append(True)

        replay.on_settings_saved("accent")
        replay.on_settings_saved("replay_folder")
        replay.on_settings_saved("replay_quality")

        assert restarted == [True]

    def test_a_normal_recording_holds_it_and_its_end_releases_it(self, make_controller):
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[])
        seen = []
        controller.replay.buffering.hold = lambda: seen.append("hold")
        controller.replay.buffering.release = lambda: seen.append("release")

        controller.recording.starting.before_backend()
        controller.recording_status.ended()

        assert seen == ["hold", "release"]

    def test_the_shortcut_saves_without_closing_anything(self, make_controller):
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[])
        saved = []
        controller.replay.saving.save = lambda: saved.append(True)
        closed = []
        controller.drawing.close = lambda: closed.append(True)

        controller.use_tool("replay")

        assert saved == [True] and closed == []


class TestTheChooserBar:
    def test_enter_saves_and_esc_cancels(self):
        bar = ReplayBar([(60, "1 min"), (90, "All (1:30)")])
        said = []
        bar.saveClicked.connect(lambda: said.append("save"))
        bar.cancelClicked.connect(lambda: said.append("cancel"))

        from PySide6.QtTest import QTest

        QTest.keyClick(bar, Qt.Key.Key_Return)
        QTest.keyClick(bar, Qt.Key.Key_Escape)

        assert said == ["save", "cancel"]

    def test_a_window_that_cannot_be_found_is_greyed_with_why(self):
        bar = ReplayBar([(90, "All (1:30)")], "No window known")

        assert not bar.window_button._enabled
        assert bar.window_button.toolTip() == "No window known"

    def test_it_paints(self):
        bar = ReplayBar([(60, "1 min"), (90, "All (1:30)")])
        bar.show_length(90)
        bar.show_window(False)

        assert not bar.grab().isNull()


class _Entries:
    def __init__(self):
        self.deleted = []
        self.restored = False

    def do(self, action, entry):
        self.deleted.append(entry)
        return SimpleNamespace(said="Deleted")

    def undo(self):
        self.restored = True
        return SimpleNamespace(select=Path("x"))


class _Card:
    def __init__(self):
        self.thumbnail = SimpleNamespace(picture=QImage(), duration="0:30")
        self.shown = None
        self.finished = None

    def show_content(self, content):
        self.shown = content

    def done(self, title, icon=""):
        self.finished = title


class TestTheSavedCard:
    def _card(self):
        entries = _Entries()
        return ReplayCard(None, None, None, None, entries), entries

    def test_it_offers_edit_folder_and_delete(self):
        card, _entries = self._card()

        actions = card._actions(Path("/r/replay.mp4"), False)

        assert [a.label for a in actions] == ["Edit", "Show in folder", "Delete"]

    def test_delete_goes_from_recents_and_can_be_undone(self):
        card, entries = self._card()
        shown = _Card()

        card.delete(Path("/r/replay.mp4"), shown)
        assert entries.deleted == [Path("/r/replay.mp4")]
        assert [a.label for a in shown.shown.actions] == ["Undo"]

        shown.shown.actions[0].run(shown)
        assert entries.restored and shown.finished == "Restored"


class TestTidying:
    def _saves(self, tmp_path):
        folder = tmp_path / "Replays"
        folder.mkdir()
        old, new, elsewhere = folder / "old.mp4", folder / "new.mp4", tmp_path / "mine.mp4"
        for path in (old, new, elsewhere):
            path.write_bytes(b"12345")
        (folder / "not-ours.mp4").write_bytes(b"x")
        saved = {
            str(old): "2026-01-01", str(new): "2026-12-10", str(elsewhere): "2026-01-01",
        }
        return folder, saved

    def test_only_old_saves_of_ours_in_the_folder_go(self, tmp_path):
        folder, saved = self._saves(tmp_path)

        kept, removed = tidy(saved, folder, 30, datetime.date(2026, 12, 12))

        assert removed == [folder / "old.mp4"]
        assert (folder / "not-ours.mp4").exists() and (tmp_path / "mine.mp4").exists()
        assert list(kept) == [str(folder / "new.mp4")]

    def test_what_is_there_now(self, tmp_path):
        folder, saved = self._saves(tmp_path)

        assert summary(saved, folder) == (2, 10)

    def test_off_nothing_is_touched(self, tmp_path):
        setup_desktop.save_replay_folder(str(tmp_path))
        (tmp_path / "a.mp4").write_bytes(b"x")
        remember_saved(tmp_path / "a.mp4", datetime.date(2020, 1, 1))

        assert ReplayTidying(remove=pytest.fail).tidy_now() == []

    def test_on_it_trashes_and_forgets(self, tmp_path):
        setup_desktop.save_replay_folder(str(tmp_path))
        setup_desktop.save_replay_cleanup(True)
        setup_desktop.save_replay_cleanup_days(7)
        (tmp_path / "a.mp4").write_bytes(b"x")
        remember_saved(tmp_path / "a.mp4", datetime.date(2026, 12, 1))
        gone = []

        tidying = ReplayTidying(today=lambda: datetime.date(2026, 12, 12), remove=gone.append)

        assert tidying.tidy_now() == [tmp_path / "a.mp4"] == gone
        assert setup_desktop.load_saved_replays() == {}


class TestSettings:
    @pytest.fixture(autouse=True)
    def desk(self, monkeypatch):
        monkeypatch.setattr(platform, "is_windows", lambda: False)
        monkeypatch.setattr(platform.current, "records_cursor", lambda: True)
        monkeypatch.setattr(platform.current, "input_watch_unavailable_reason", lambda: "")
        buffer = SimpleNamespace(
            is_available=lambda: True, unavailable_reason=lambda: None,
            records_all_monitors=True, controls_size_and_quality=True,
        )
        from snipux.settings.pages.recording import page as page_module

        monkeypatch.setattr(page_module, "replay_buffer", lambda: buffer)

    def test_off_by_default_with_an_estimate(self, tmp_path):
        page = RecordingPage(Writer(tmp_path))

        assert page.replay.enabled.value() is False
        assert "About" in page.replay.estimate.description.text()

    def test_each_choice_is_saved(self, tmp_path):
        page = RecordingPage(Writer(tmp_path))

        page.replay.keep.set_value(300)
        page.replay.keep.changed.emit(300)
        page.replay.quality.changed.emit("high")

        assert setup_desktop.load_replay_keep(tmp_path) == 300
        assert setup_desktop.load_replay_quality(tmp_path) == "high"

    def test_the_age_is_only_chosen_with_the_toggle_on(self, tmp_path):
        page = RecordingPage(Writer(tmp_path))
        saving = page.replay_saving

        assert not saving.days_row.isEnabled()
        saving.cleanup.changed.emit(True)
        saving.cleanup.set_value(True)
        saving._show_days()

        assert saving.days_row.isEnabled()
        assert setup_desktop.load_replay_cleanup(tmp_path) is True

    def test_the_folder_says_what_is_in_it(self, tmp_path):
        folder = tmp_path / "Replays"
        folder.mkdir()
        (folder / "a.mp4").write_bytes(b"x" * 2048)
        setup_desktop.save_replay_folder(str(folder), tmp_path)
        setup_desktop.save_saved_replays({str(folder / "a.mp4"): "2026-12-12"}, tmp_path)

        page = RecordingPage(Writer(tmp_path))

        assert "1 replay" in page.replay_saving.folder_row.description.text()

    def test_one_that_cannot_run_is_greyed_with_why(self, tmp_path, monkeypatch):
        from snipux.settings.pages.recording import page as page_module

        buffer = SimpleNamespace(
            is_available=lambda: False, unavailable_reason=lambda: "needs ffmpeg",
            records_all_monitors=False, controls_size_and_quality=False,
        )
        monkeypatch.setattr(page_module, "replay_buffer", lambda: buffer)

        page = RecordingPage(Writer(tmp_path))

        assert not page.replay.enabled.isEnabled()
        assert page.replay.enabled.description.text() == "needs ffmpeg"
