from pathlib import Path

from snipux import platform
from snipux.app.crash_notice import CrashNotice
from snipux.app.notices import Notices
from app_support import qapp  # noqa: F401

_LOG = Path("/nowhere/crash.log")


class FakeTray:
    shown = True

    def __init__(self):
        self.messages = []
        self.on_click = None

    def show_message(self, title, message, icon):
        self.messages.append(message)
        self.on_click = None

    def on_balloon_click(self, then):
        self.on_click = then


def _notice(reported):
    tray = FakeTray()
    return tray, CrashNotice(Notices(tray), lambda: _LOG, report=reported.append)


def test_without_buttons_a_click_on_the_balloon_reports_the_crash(qapp, monkeypatch):
    monkeypatch.setattr(platform.current, "notify_with_actions", lambda *_args: False)
    reported = []
    tray, notice = _notice(reported)

    notice.tell("Something went wrong: boom.")

    assert tray.messages == ["Something went wrong: boom. Click here to report it."]
    tray.on_click()
    assert reported == [_LOG]


def test_the_report_button_reports_the_crash(qapp, monkeypatch):
    shown = []
    monkeypatch.setattr(
        platform.current, "notify_with_actions",
        lambda notification, on_action, on_failed: not shown.append((notification, on_action)),
    )
    reported = []
    tray, notice = _notice(reported)

    notice.tell("Something went wrong: boom.")

    notification, on_action = shown[0]
    assert notification.body == "Something went wrong: boom."
    assert ("report", "Report this crash") in notification.actions
    assert tray.messages == []
    on_action("report")
    on_action(platform.CLICKED)
    assert reported == [_LOG, _LOG]


def test_dismissing_it_reports_nothing(qapp, monkeypatch):
    shown = []
    monkeypatch.setattr(
        platform.current, "notify_with_actions",
        lambda notification, on_action, on_failed: not shown.append(on_action),
    )
    reported = []
    _tray, notice = _notice(reported)

    notice.tell("Something went wrong: boom.")
    shown[0]("closed")

    assert reported == []


def test_it_is_said_with_confirmations_switched_off(qapp, monkeypatch):
    from snipux import setup_desktop

    monkeypatch.setattr(setup_desktop, "load_confirmations", lambda cd=None: False)
    monkeypatch.setattr(platform.current, "notify_with_actions", lambda *_args: False)
    tray, notice = _notice([])

    notice.tell("Something went wrong: boom.")

    assert len(tray.messages) == 1
