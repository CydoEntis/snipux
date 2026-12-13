"""Each Pro feature where it is reached from: locked while enforced and no
key is held, exactly as before while Pro is off."""

from __future__ import annotations

from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPointF, QRectF, QSizeF
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from player_support import (  # noqa: F401 - fixtures
    _a_current_ffmpeg, _picture, _recording, exporting, qapp, windows,
)
from pro_support import (  # noqa: F401 - fixtures
    _no_card_left, enforced, hold, lemon, no_network, valid,
)
from snipux.pro import gate


@pytest.fixture
def player(windows, tmp_path, exporting):
    window = windows(_recording(tmp_path, "clip.mp4"))
    window.playback.player.errorOccurred.disconnect()
    window.resize(1000, 700)
    window.state.duration = window.state.end = 10.0
    window.state.fps = 30.0
    window.canvas.set_frame(_picture(), 4.0)
    window.state.position = 4.0
    QApplication.processEvents()
    return window


def _refused(feature_words: str) -> bool:
    card = gate.showing()
    return card is not None and feature_words in card.heading.text()


class TestTheRecordingEditor:
    @pytest.mark.parametrize("kind, words", [
        ("zoom", "Zoom in a recording"), ("speed", "Speeding up"),
    ])
    def test_effects_from_the_shelf(self, player, enforced, kind, words):
        player.effects.add(kind)

        assert player.effects.count == 0
        assert _refused(words)

    @pytest.mark.parametrize("kind", ["cut", "slow", "hide"])
    def test_the_free_ones_are_not(self, player, enforced, kind):
        player.effects.add(kind)

        assert player.effects.count == 1
        assert gate.showing() is None

    def test_off_every_one_goes_on(self, player, no_network):
        player.effects.add("zoom")
        player.effects.add("speed")

        assert player.effects.count == 2
        assert gate.showing() is None

    def test_unlocked_they_go_on(self, player, enforced):
        hold()

        player.effects.add("zoom")

        assert player.effects.count == 1

    def test_faster_from_here(self, player, enforced):
        player.trimming.mark_faster()

        assert not player.trimming.is_speeding()
        assert _refused("Speeding up")

    def test_a_slow_stretch_is_not_made_fast(self, player, enforced):
        player.effects.add("slow")

        player.effects.set_times(2)

        assert player.state.stretches[0].times < 1

    def test_cut_silence(self, player, enforced):
        player.silence.run()

        assert _refused("Cut silence")
        assert player.state.cuts == []

    def test_a_close_up_by_hand(self, player, enforced):
        player.close_up_here()

        assert not player.edit.store.marks
        assert _refused("Zoom in a recording")

    def test_close_ups_on_clicks(self, player, enforced):
        player.close_ups.close_up_on_clicks()

        assert _refused("Zoom in a recording")

    def test_hide_sensitive(self, player, enforced):
        player.hiding.start()

        assert not player.hiding.busy
        assert _refused("Hide sensitive in recordings")

    def test_more_menu_badges(self, player, enforced):
        rows = {row[0]: row for row in player.shortening.rows()}

        assert rows["faster"][3] == "Pro"
        assert rows["silence"][3] == "Pro"
        assert rows["hide"][3] == "Pro"
        assert rows["cut"][3] == "X"

    def test_no_badges_while_off(self, player):
        rows = {row[0]: row for row in player.shortening.rows()}

        assert rows["faster"][3] == "F"
        assert rows["silence"][3] == ""
        assert rows["hide"][3] == ""


class TestBackdrop:
    @pytest.fixture
    def review(self, monkeypatch):
        from snipux import setup_desktop
        from snipux.backdrop import Backdrop
        from snipux.review import ReviewWindow

        monkeypatch.setattr(setup_desktop, "load_backdrop", lambda: Backdrop())
        monkeypatch.setattr(setup_desktop, "save_backdrop", lambda backdrop: None)
        image = QImage(400, 300, QImage.Format.Format_RGB32)
        image.fill(0xFF336699)
        window = ReviewWindow(image)
        yield window
        window.discard_unsaved_work()
        window.close()

    def test_the_button_is_refused(self, review, enforced):
        review.footer_bar.backdrop_button.click()

        assert not review.backing.is_on
        assert _refused("Backdrop")

    def test_and_its_options(self, review, enforced):
        review.footer_bar.backdrop_caret.click()

        assert not review.backing.is_open()
        assert _refused("Backdrop")

    def test_every_new_capture_quietly_goes_without(self, review, enforced):
        review.start_as_capture()

        assert not review.backing.is_on
        assert gate.showing() is None

    def test_off_it_works(self, review, no_network):
        review.footer_bar.backdrop_button.click()

        assert review.backing.is_on


class TestRecordSteps:
    @pytest.fixture
    def flow(self):
        from snipux.app.steps.flow import StepsFlow
        from snipux.capture import BackendRegistry, Frame

        backend = Mock(
            capture=lambda: Frame(
                image=QImage(80, 60, QImage.Format.Format_RGB32),
                logical_origin=QPointF(0, 0), logical_size=QSizeF(80, 60),
            ),
            is_available=lambda: True, is_unnoticed=lambda: True,
        )
        screens = Mock(geometries=lambda: [QRectF(0, 0, 80, 60)])
        flow = StepsFlow(BackendRegistry([backend]), screens, Mock())
        yield flow
        flow.discard()

    def test_refused(self, flow, enforced):
        flow.start_or_take()

        assert not flow.is_running
        assert _refused("Record steps")

    def test_the_tray_says_pro(self, enforced):
        from snipux.app.tray.menu import TrayMenu

        menu = TrayMenu()

        assert menu.steps_action.text() == "Make a how-to guide\tPro"
        hold()
        menu.show_badges()
        assert menu.steps_action.text() == "Make a how-to guide"

    def test_and_not_while_off(self):
        from snipux.app.tray.menu import TrayMenu

        assert TrayMenu().steps_action.text() == "Make a how-to guide"


class TestTheAITool:
    def toolbox(self):
        from snipux.mcp.toolbox import Tool, ToolBox, text_content
        from snipux.mcp.tools import needs_pro

        ran = []
        tool = Tool(
            "echo", "Says it back.", {"type": "object", "properties": {}},
            lambda arguments: ran.append(True) or [text_content("hi")],
        )
        return ToolBox([tool], refusal=needs_pro), ran

    def test_still_lists_its_tools(self, enforced):
        box, _ran = self.toolbox()

        assert [spec["name"] for spec in box.specs()] == ["echo"]

    def test_a_call_is_a_clear_error(self, enforced):
        box, ran = self.toolbox()

        answer = box.call("echo", {})

        assert answer["isError"] is True
        assert "needs Snipux Pro" in answer["content"][0]["text"]
        assert ran == []

    def test_unlocked_it_runs(self, enforced):
        hold()
        box, ran = self.toolbox()

        assert box.call("echo", {})["isError"] is False
        assert ran == [True]

    def test_off_it_runs(self, no_network):
        box, ran = self.toolbox()

        assert box.call("echo", {})["isError"] is False

    def test_the_real_toolbox_is_gated_too(self, enforced):
        from snipux.mcp.tools import build_toolbox

        box = build_toolbox(machine=Mock(), resident=Mock(), cutter=Mock())
        name = box.specs()[0]["name"]

        assert box.call(name, {})["isError"] is True


class TestInstantReplay:
    def buffering(self, tmp_path):
        from snipux import setup_desktop
        from snipux.app.replay.buffering import Buffering
        from snipux.app.replay.runner import BufferRunner

        made = []
        setup_desktop.save_replay_enabled(True)
        buffering = Buffering(
            lambda: None, Mock(), make_buffer=lambda _registry: made.append(True),
            make_runner=lambda _off: BufferRunner(False),
            folder=lambda: tmp_path / "buffer", empty=lambda: None,
        )
        return buffering, made

    def test_locked_it_never_starts_and_says_nothing(self, tmp_path, enforced):
        buffering, made = self.buffering(tmp_path)

        buffering.apply_settings()

        assert made == [] and not buffering.is_on
        assert gate.showing() is None

    def replay(self):
        from snipux.app.replay import InstantReplay
        from snipux.app.tray.icon import TrayIcon
        from snipux.app.tray.menu import TrayMenu

        replay = InstantReplay(
            lambda: None, TrayIcon(), TrayMenu(), Mock(), None, None,
            Mock(available=lambda: False), None, None,
        )
        replay.saving.save = Mock()
        return replay

    def test_turning_it_on_from_the_tray_shows_the_card(self, enforced):
        from snipux import setup_desktop

        setup_desktop.save_replay_enabled(False)
        replay = self.replay()

        replay.toggle()

        assert not setup_desktop.load_replay_enabled()
        assert _refused("Instant replay")

    def test_saving_one_shows_it_too(self, enforced):
        replay = self.replay()

        replay.save()

        replay.saving.save.assert_not_called()
        assert _refused("Instant replay")

    def test_off_saving_goes_on(self, no_network):
        replay = self.replay()

        replay.save()

        replay.saving.save.assert_called_once()

    def test_the_tray_says_pro(self, enforced):
        from snipux.app.tray.menu import TrayMenu

        assert TrayMenu().replay_toggle_action.text() == "Turn on\tPro"


class TestTheResidentsChecks:
    def checks(self):
        from snipux.app.pro import ProChecks

        notices = Mock()
        return ProChecks(notices, lambda: None), notices

    def test_off_there_is_no_timer_and_no_request(self, no_network):
        hold(days_ago=45)
        checks, _notices = self.checks()

        assert checks.timer is None
        assert not checks.check_if_due()

    def test_not_due_nothing_is_asked(self, enforced, no_network):
        hold(days_ago=10)
        checks, _notices = self.checks()

        assert not checks.check_if_due()

    def test_due_it_asks_and_moves_the_date(self, enforced, lemon):
        from snipux.pro import licence

        hold(days_ago=31)
        lemon.answer(200, valid())
        checks, _notices = self.checks()

        assert checks.check_if_due()
        _wait_for(lambda: checks._call is None)

        assert not licence.load().is_due()
        assert lemon.asked[0][0] == "validate"

    def test_offline_within_the_grace_it_stays_unlocked_quietly(self, enforced, lemon):
        from snipux import pro

        hold(days_ago=45)
        lemon.answer(0, OSError("offline"))
        checks, notices = self.checks()

        checks.check_if_due()
        _wait_for(lambda: checks._call is None)

        assert pro.is_unlocked("backdrop")
        notices.warn.assert_not_called()

    def test_offline_past_it_locks_and_says_so_once(self, enforced, lemon):
        from snipux import pro

        hold(days_ago=61)
        lemon.answer(0, OSError("offline")).answer(0, OSError("offline"))
        checks, notices = self.checks()

        for _ in range(2):
            checks.check_if_due()
            _wait_for(lambda: checks._call is None)

        assert pro.is_locked("backdrop")
        assert notices.warn.call_count == 1

    def test_a_refund_locks_at_the_next_check(self, enforced, lemon):
        from snipux import pro

        hold(days_ago=31)
        lemon.answer(200, {**valid("disabled"), "valid": False})
        checks, notices = self.checks()

        checks.check_if_due()
        _wait_for(lambda: checks._call is None)

        assert pro.is_locked("backdrop")
        assert "turned off" in notices.warn.call_args[0][0]


def _wait_for(done, timeout_s: float = 5.0) -> None:
    import time

    end = time.monotonic() + timeout_s
    while not done():
        assert time.monotonic() < end, "it never finished"
        QApplication.processEvents()
        time.sleep(0.005)
    QApplication.processEvents()
