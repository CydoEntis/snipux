from PySide6.QtGui import QColor, QIcon, QImage
from PySide6.QtWidgets import QSystemTrayIcon

from snipux import setup_desktop
from snipux.app.notices import Notices
from app_support import qapp  # noqa: F401


class FakeTray:
    shown = True

    def __init__(self):
        self.icons = []

    def show_message(self, title, message, icon):
        self.icons.append(icon)


def test_a_snip_is_shown_as_itself(qapp):
    image = QImage(800, 400, QImage.Format.Format_RGB32)
    image.fill(QColor("#ff0000"))
    tray = FakeTray()
    Notices(tray).say("Copied to clipboard", image)
    shown = tray.icons[0].pixmap(256, 256).toImage()
    assert shown.pixelColor(shown.width() // 2, shown.height() // 2) == QColor("#ff0000")


def test_other_messages_carry_the_logo_and_warnings_stay_warnings(qapp):
    tray = FakeTray()
    Notices(tray).say("Recording discarded.")
    Notices(tray).warn("Could not save")
    assert isinstance(tray.icons[0], QIcon) and not tray.icons[0].isNull()
    assert tray.icons[1] == QSystemTrayIcon.MessageIcon.Warning


def test_confirmations_are_said_until_switched_off(qapp, monkeypatch):
    tray = FakeTray()
    Notices(tray).confirm("Copied to clipboard")
    assert len(tray.icons) == 1

    monkeypatch.setattr(setup_desktop, "load_confirmations", lambda cd=None: False)
    Notices(tray).confirm("Copied to clipboard")

    assert len(tray.icons) == 1


def test_everything_else_is_said_with_confirmations_off(qapp, monkeypatch):
    monkeypatch.setattr(setup_desktop, "load_confirmations", lambda cd=None: False)
    tray = FakeTray()

    Notices(tray).say("Recording discarded.")
    Notices(tray).warn("Could not save")
    Notices(tray).notify("No screen", title="Snip failed", warning=True)

    assert len(tray.icons) == 3
