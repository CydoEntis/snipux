"""What Snipux Pro shows: the locked card, the badges, the Settings page,
and the resident's checks."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication, QPushButton

from pro_support import (  # noqa: F401 - fixtures
    _no_card_left, activated, enforced, hold, lemon, no_network, valid,
)
from snipux.pro import gate, licence
from snipux.pro.badges import attach_badge
from snipux.pro.card import LockedCard
from snipux.pro.licence import Licence, Standing


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


class TestTheGate:
    def test_off_it_lets_everything_through_and_shows_nothing(self, no_network):
        assert gate.allow("backdrop")
        assert gate.showing() is None

    def test_locked_it_stops_and_shows_the_card(self, enforced):
        assert not gate.allow("cut_silence")

        card = gate.showing()
        assert isinstance(card, LockedCard)
        assert card.heading.text() == "Cut silence is part of Snipux Pro"
        assert card.buy_button.text() == "Buy Pro"
        assert card.key_button.text() == "Enter key"

    def test_unlocked_it_lets_through(self, enforced):
        hold(days_ago=1)

        assert gate.allow("cut_silence")
        assert gate.showing() is None

    def test_one_card_at_a_time(self, enforced):
        gate.allow("backdrop")
        first = gate.showing()
        gate.allow("record_steps")

        assert not first.isVisible()
        assert "Record steps" in gate.showing().heading.text()

    def test_enter_key_opens_what_the_resident_said(self, enforced, monkeypatch):
        opened = []
        monkeypatch.setattr(gate, "_enter_key", lambda: opened.append(True))
        gate.allow("backdrop")

        gate.showing().key_button.click()

        assert opened == [True]
        assert gate.showing() is None

    def test_without_one_there_is_no_enter_key(self, enforced, monkeypatch):
        monkeypatch.setattr(gate, "_enter_key", None)
        gate.allow("backdrop")

        assert gate.showing().key_button.isHidden()

    def test_buy_opens_the_store(self, enforced, monkeypatch):
        from snipux.pro import card, shop

        opened = []
        monkeypatch.setattr(card.QDesktopServices, "openUrl", lambda url: opened.append(url))
        gate.allow("backdrop")

        gate.showing().buy_button.click()

        assert [url.toString() for url in opened] == [shop.STORE_URL]

    def test_it_never_offers_a_trial(self, enforced):
        for held in (None, 70, "refused"):
            licence.forget()
            if held == 70:
                hold(days_ago=70)
            elif held:
                hold(refused="This key has been turned off.")
            gate.allow("backdrop")
            words = gate.showing().heading.text() + gate.showing().detail.text()
            assert "trial" not in words.lower()

    def test_offline_too_long_it_says_why(self, enforced):
        hold(days_ago=61)

        gate.allow("backdrop")

        assert "60 days" in gate.showing().detail.text()

    def test_refused_it_says_what_lemon_squeezy_said(self, enforced):
        hold(refused="This key has been turned off.")

        gate.allow("backdrop")

        assert gate.showing().detail.text() == "This key has been turned off."


class TestBadges:
    def test_none_while_off(self):
        host = QPushButton("Backdrop")

        assert attach_badge(host, "backdrop") is None

    def test_on_a_locked_feature(self, enforced):
        host = QPushButton("Backdrop")
        host.resize(120, 30)

        badge = attach_badge(host, "backdrop")

        assert not badge.isHidden()
        assert badge.text() == "Pro"
        assert badge.geometry().right() <= host.width()

    def test_gone_once_a_key_is_activated(self, enforced):
        host = QPushButton("Backdrop")
        badge = attach_badge(host, "backdrop")

        hold()

        assert badge.isHidden()

    def test_painted_ones_show_on_the_shelf(self, enforced):
        from snipux.player.effects.shelf import EffectsShelf

        shelf = EffectsShelf()
        shelf.resize(900, 56)
        zoom, cut = shelf.cards["zoom"], shelf.cards["cut"]
        zoom.resize(150, 44)
        cut.resize(150, 44)

        assert _has_badge_colour(zoom.grab().toImage())
        assert not _has_badge_colour(cut.grab().toImage())


def _has_badge_colour(image) -> bool:
    from PySide6.QtGui import QColor

    wanted = QColor("#f5b84b")
    return any(
        image.pixelColor(x, y) == wanted
        for x in range(image.width() - 40, image.width()) for y in range(0, 22)
    )


class TestTheSettingsPage:
    def window(self, tmp_path):
        from snipux.settings import SettingsWindow

        return SettingsWindow(config_dir=tmp_path)

    def test_not_there_while_off(self, tmp_path, no_network):
        window = self.window(tmp_path)

        assert "pro" not in window.sidebar.buttons
        assert "pro" not in window.pages
        window.close()

    def test_there_when_enforced(self, tmp_path, enforced):
        window = self.window(tmp_path)

        assert list(window.sidebar.buttons)[-1] == "pro"
        page = window.pages["pro"]
        assert not page.key_row.isHidden()
        assert page.computer_row.isHidden()
        assert "Not active" in page.status.description.text()
        window.close()

    def test_activating(self, tmp_path, enforced, lemon):
        lemon.answer(200, activated("inst-7"))
        window = self.window(tmp_path)
        page = window.pages["pro"]
        page.key_field.setText("  KEY-ABCD ")

        page.activate_button.click()
        _wait_for(lambda: not page.requests.busy)

        held = licence.load()
        assert (held.key, held.instance_id) == ("KEY-ABCD", "inst-7")
        assert held.standing() is Standing.ACTIVE
        assert page.key_row.isHidden() and not page.computer_row.isHidden()
        assert "ABCD" in page.computer_row.description.text()
        assert "active" in page.message.text()
        window.close()

    def test_a_refused_key_is_said_and_nothing_kept(self, tmp_path, enforced, lemon):
        lemon.answer(404, {"activated": False, "error": "license_key not found."})
        window = self.window(tmp_path)
        page = window.pages["pro"]
        page.key_field.setText("NOPE")

        page.activate_button.click()
        _wait_for(lambda: not page.requests.busy)

        assert licence.load() == Licence()
        assert "does not know that key" in page.message.text()
        assert page.key_field.text() == "NOPE"
        window.close()

    def test_deactivating_frees_this_computer(self, tmp_path, enforced, lemon):
        hold()
        lemon.answer(200, {"deactivated": True, "error": None})
        window = self.window(tmp_path)
        page = window.pages["pro"]

        page.deactivate_button.click()
        _wait_for(lambda: not page.requests.busy)

        assert licence.load() == Licence()
        assert not page.key_row.isHidden()
        assert lemon.asked[0][0] == "deactivate"
        window.close()

    def test_checking_now(self, tmp_path, enforced, lemon):
        hold(days_ago=61)
        lemon.answer(200, valid())
        window = self.window(tmp_path)
        page = window.pages["pro"]
        assert "Locked" in page.status.description.text()

        page.check_button.click()
        _wait_for(lambda: not page.requests.busy)

        assert licence.load().standing() is Standing.ACTIVE
        assert page.status.description.text() == "Active on this computer."
        window.close()


def _wait_for(done, timeout_s: float = 5.0) -> None:
    import time

    end = time.monotonic() + timeout_s
    while not done():
        assert time.monotonic() < end, "it never finished"
        QApplication.processEvents()
        time.sleep(0.005)
    QApplication.processEvents()
