"""The notification after a snip, and what its buttons do."""

import time
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QRectF
from PySide6.QtGui import QDesktopServices, QColor, QGuiApplication, QImage

from snipux import output, platform, setup_desktop
from snipux.app.notices import Notices
from snipux.app.snip.announcement import SnipAnnouncement
from snipux.app.tray.icon import TrayIcon
from snipux.resultcard import ResultCards
from app_support import qapp  # noqa: F401


def until(condition, seconds=10.0):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "it never happened"
        QCoreApplication.processEvents()
        time.sleep(0.002)


class Record:
    """Stands in for the editors and the recent saves."""

    def __init__(self):
        self.did = []

    def open(self, path):
        self.did.append(("open", path))

    def add(self, path):
        self.did.append(("add", path))

    def open_path(self, path):
        self.did.append(("edit file", path))

    def open_picture(self, image):
        self.did.append(("edit picture", image.size()))


class Tray:
    shown = True

    def __init__(self):
        self.messages = []
        self.click = None

    def show_message(self, title, message, icon):
        self.messages.append(message)

    def on_balloon_click(self, then):
        self.click = then


class Desktop:
    """A desktop that can show buttons, keeping what it was asked to."""

    def __init__(self, monkeypatch):
        self.shown = []
        monkeypatch.setattr(
            platform.current, "notify_with_actions", self.notify, raising=False
        )

    def notify(self, notification, on_action, on_failed):
        self.shown.append(notification)
        self.press, self.fail = on_action, on_failed
        return True


@pytest.fixture
def announcing(qapp):
    editors, saves, tray = Record(), Record(), Tray()
    notices = Notices(tray)
    return SnipAnnouncement(saves, editors, notices), editors, saves, tray


def picture():
    image = QImage(630, 392, QImage.Format.Format_RGB32)
    image.fill(QColor("#336699"))
    return image


def saved(tmp_path):
    folder = tmp_path / "Pictures"
    folder.mkdir()
    path = folder / "snip.png"
    path.write_bytes(b"x" * 25_100)
    return path


def labels(notification):
    return [label for key, label in notification.actions if key != platform.CLICKED]


def test_a_copy_offers_edit_and_save(announcing, monkeypatch):
    announcement, _, _, tray = announcing
    desktop = Desktop(monkeypatch)

    announcement.show(picture(), None, False)

    (shown,) = desktop.shown
    assert shown.title == "Screenshot copied"
    assert shown.body == "630 × 392"
    assert labels(shown) == ["Edit", "Save"]
    # Buttons, though there is a tray icon to hang a balloon from.
    assert tray.messages == []


@pytest.mark.parametrize(
    "copied, title",
    [(False, "Screenshot saved"), (True, "Screenshot saved and copied")],
)
def test_a_save_says_how_big_and_where(announcing, monkeypatch, tmp_path, copied, title):
    desktop = Desktop(monkeypatch)

    announcing[0].show(picture(), saved(tmp_path), copied)

    (shown,) = desktop.shown
    assert shown.title == title
    assert shown.body == "630 × 392 · 25.1 kB\nPictures/snip.png"
    assert labels(shown) == ["Open", "Edit"]


@pytest.mark.parametrize(
    "key, did",
    [("open", "open"), ("edit", "edit file"), (platform.CLICKED, "edit file")],
)
def test_the_buttons_of_a_saved_snip(announcing, monkeypatch, tmp_path, key, did):
    announcement, editors, saves, _ = announcing
    desktop = Desktop(monkeypatch)
    path = saved(tmp_path)
    announcement.show(picture(), path, False)

    desktop.press(key)

    assert editors.did + saves.did == [(did, path)]


@pytest.mark.parametrize("key", ["edit", platform.CLICKED])
def test_a_copied_snip_is_edited_from_memory(announcing, monkeypatch, key):
    announcement, editors, _, _ = announcing
    desktop = Desktop(monkeypatch)
    announcement.show(picture(), None, False)

    desktop.press(key)

    assert editors.did == [("edit picture", picture().size())]


def test_save_writes_it_to_the_save_folder_and_says_so(announcing, monkeypatch, tmp_path):
    announcement, _, saves, tray = announcing
    desktop = Desktop(monkeypatch)
    setup_desktop.save_save_folder(tmp_path / "snips")
    announcement.show(picture(), None, False)
    assert not (tmp_path / "snips").exists()

    desktop.press("save")
    until(lambda: tray.messages)

    (path,) = (tmp_path / "snips").iterdir()
    assert QImage(str(path)).size() == picture().size()
    assert saves.did == [("add", path)]
    assert tray.messages == [f"Saved to snips/{path.name}"]
    assert output.saves_in_flight() == 0


def test_a_save_that_fails_says_why(announcing, monkeypatch, tmp_path):
    announcement, _, saves, tray = announcing
    desktop = Desktop(monkeypatch)
    (tmp_path / "taken").write_text("a file where the folder should be")
    setup_desktop.save_save_folder(tmp_path / "taken")
    announcement.show(picture(), None, False)

    desktop.press("save")

    assert tray.messages[0].startswith("Could not save: ")
    assert saves.did == []


def test_switched_off_there_is_no_notification(announcing, monkeypatch):
    announcement, _, _, tray = announcing
    desktop = Desktop(monkeypatch)
    monkeypatch.setattr(setup_desktop, "load_confirmations", lambda cd=None: False)

    announcement.show(picture(), None, False)

    assert desktop.shown == [] and tray.messages == []


def test_without_buttons_it_is_a_balloon_whose_click_edits(announcing):
    announcement, editors, _, tray = announcing

    announcement.show(picture(), None, False)
    tray.click()

    assert tray.messages == ["Copied to clipboard"]
    assert editors.did == [("edit picture", picture().size())]


def test_one_that_turns_out_not_to_show_becomes_a_balloon(announcing, monkeypatch):
    announcement, _, _, tray = announcing
    desktop = Desktop(monkeypatch)
    announcement.show(picture(), None, False)

    desktop.fail()

    assert tray.messages == ["Copied to clipboard"]


def test_a_click_belongs_to_the_balloon_that_is_up(qapp):
    tray, clicked = TrayIcon(), []
    tray.show_message("Snipux", "Copied to clipboard")
    tray.on_balloon_click(lambda: clicked.append(True))

    tray.qt.messageClicked.emit()
    tray.qt.messageClicked.emit()

    assert clicked == [True]

    tray.on_balloon_click(lambda: clicked.append(True))
    tray.show_message("Snipux", "Could not save")
    tray.qt.messageClicked.emit()

    assert clicked == [True]


@pytest.fixture
def carded(qapp, monkeypatch):
    """The same, where a card can be shown."""
    monkeypatch.setattr(platform.current, "shows_result_card", lambda: True, raising=False)
    editors, saves, tray = Record(), Record(), Tray()
    cards = ResultCards(lambda near: QRectF(0, 0, 800, 600))
    announcement = SnipAnnouncement(saves, editors, Notices(tray), cards)
    yield announcement, cards, editors, saves, tray
    cards.close()


def offered(card):
    return [button.label for button in card.buttons]


def test_a_copy_is_confirmed_by_a_card_and_no_notification(carded, monkeypatch):
    announcement, cards, _, _, tray = carded
    desktop = Desktop(monkeypatch)

    announcement.show(picture(), None, False, window="Vault — codes")
    until(lambda: cards.card)

    assert cards.card.title.text == "Copied to clipboard"
    size = picture().size()
    assert cards.card.detail.text == f"{size.width()} × {size.height()} · Vault — codes"
    assert cards.card.accessibleName() == (
        f"Copied to clipboard, {size.width()} by {size.height()}"
    )
    assert offered(cards.card) == ["Save", "Edit"]
    assert desktop.shown == [] and tray.messages == []


@pytest.mark.parametrize("copied, title, buttons", [
    (False, "Saved", ["Copy", "Edit"]),
    (True, "Copied and saved", ["Open folder", "Edit"]),
])
def test_a_save_has_a_card_that_says_where(carded, tmp_path, copied, title, buttons):
    announcement, cards, _, _, _ = carded
    path = saved(tmp_path)

    announcement.show(picture(), path, copied)
    until(lambda: cards.card)

    assert cards.card.title.text == title
    assert cards.card.detail.text.endswith(path.name)
    assert offered(cards.card) == buttons


def test_save_changes_the_card_in_place(carded, tmp_path):
    announcement, cards, _, saves, tray = carded
    setup_desktop.save_save_folder(tmp_path / "snips")
    announcement.show(picture(), None, False)
    until(lambda: cards.card)
    card = cards.card

    card.buttons[0].click()
    until(lambda: card.title.text == "Copied and saved")

    (path,) = (tmp_path / "snips").iterdir()
    assert saves.did == [("add", path)]
    assert cards.cards == [card]
    assert card.detail.text.endswith(path.name)
    assert [button.word for button in card.buttons] == ["Saved", "Edit", "Open folder"]
    assert tray.messages == []


def test_a_failed_save_says_so_in_the_card_and_can_be_tried_again(carded, tmp_path, monkeypatch):
    announcement, cards, _, saves, tray = carded
    setup_desktop.save_save_folder(tmp_path / "snips")
    announcement.show(picture(), None, False)
    until(lambda: cards.card)
    card = cards.card

    def full(*_args, **_more):
        raise OSError("No space left")

    with monkeypatch.context() as broken:
        broken.setattr("snipux.output.save_image_later", full)
        card.buttons[0].click()

    assert card.title.text == "Could not save" and card.detail.text == "No space left"
    assert card.failed and tray.messages == [] and saves.did == []

    card.buttons[0].click()
    until(lambda: card.title.text == "Copied and saved")
    assert not card.failed


def test_open_folder_from_the_card(carded, tmp_path, monkeypatch):
    announcement, cards, _, _, _ = carded
    opened = []
    monkeypatch.setattr(
        QDesktopServices, "openUrl",
        staticmethod(lambda url: opened.append(url.toLocalFile())),
    )
    path = saved(tmp_path)
    announcement.show(picture(), path, True)
    until(lambda: cards.card)

    cards.card.buttons[0].click()

    # Compared as paths: Qt writes them with forward slashes on Windows too.
    assert [Path(folder) for folder in opened] == [path.parent]
    until(lambda: cards.card is None)


def test_copy_from_the_card_of_a_saved_snip(carded, tmp_path):
    announcement, cards, _, _, _ = carded
    path = tmp_path / "snip.png"
    picture().save(str(path))
    QGuiApplication.clipboard().clear()
    announcement.show(picture(), path, False)
    until(lambda: cards.card)

    cards.card.buttons[0].click()

    assert QGuiApplication.clipboard().image().size() == picture().size()
    assert cards.card.title.text == "Copied and saved"


@pytest.mark.parametrize("file, did", [(False, "edit picture"), (True, "edit file")])
def test_edit_from_the_card(carded, tmp_path, file, did):
    announcement, cards, editors, _, _ = carded
    announcement.show(picture(), saved(tmp_path) if file else None, False)
    until(lambda: cards.card)

    cards.card.buttons[1].click()

    assert [what for what, _ in editors.did] == [did]
    until(lambda: cards.card is None)


def test_the_thumbnail_of_a_saved_snip_opens_it_in_edit(carded, tmp_path):
    announcement, cards, editors, _, _ = carded
    path = saved(tmp_path)
    announcement.show(picture(), path, False)
    until(lambda: cards.card)

    cards.card.thumbnail.click()

    assert editors.did == [("edit file", path)]


def test_a_snip_opened_in_edit_has_a_card_with_nothing_to_press(carded):
    announcement, cards, _, _, tray = carded

    announcement.show_opened(picture())
    until(lambda: cards.card)

    assert cards.card.title.text == "Opened in Edit"
    assert offered(cards.card) == []
    assert tray.messages == []


def test_a_card_that_cannot_be_placed_becomes_the_notification(carded, monkeypatch):
    announcement, _, _, _, _ = carded
    desktop = Desktop(monkeypatch)
    monkeypatch.setattr(
        platform.current, "show_result_card", lambda widget, rect: False, raising=False
    )

    announcement.show(picture(), None, False)
    until(lambda: desktop.shown)
