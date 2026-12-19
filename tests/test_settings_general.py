"""Settings -> General."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux import platform, setup_desktop
from snipux.design import theme, tokens
from snipux.i18n import LANGUAGES, SYSTEM
from snipux.settings.pages.general import GeneralPage
from snipux.settings.writer import Writer


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def login(monkeypatch):
    """A login entry that only exists here."""
    state = SimpleNamespace(on=True, works=True, set=[])

    def set_start_at_login(enabled):
        state.set.append(enabled)
        state.on = enabled if state.works else state.on
        return state.works

    monkeypatch.setattr(platform.current, "starts_at_login", lambda: state.on)
    monkeypatch.setattr(platform.current, "set_start_at_login", set_start_at_login)
    return state


@pytest.fixture
def build(tmp_path):
    def make() -> GeneralPage:
        writer = Writer(tmp_path)
        saved, failed = [], []
        writer.saved.connect(saved.append)
        writer.failed.connect(failed.append)
        page = GeneralPage(writer)
        page.saved, page.failed = saved, failed
        return page

    return make


def test_opening_it_writes_nothing(build, tmp_path, login):
    page = build()

    page.grab()

    assert list(tmp_path.iterdir()) == []
    assert login.set == []


class TestStartup:
    @pytest.mark.parametrize("on", [True, False])
    def test_start_with_the_session_shows_what_is_true(self, build, login, on):
        login.on = on

        assert build().startup.startup.value() is on

    def test_turning_it_off_takes_the_entry_away_and_is_remembered(
        self, build, tmp_path, login
    ):
        page = build()

        page.startup.startup.toggle.click()

        assert login.set == [False]
        assert setup_desktop.load_tray_toggles(tmp_path)["startup"] is False
        assert page.saved == ["tray_toggles"]

    def test_another_toggle_leaves_a_missing_entry_alone(self, build, tmp_path, login):
        # Missing because nothing was ever set up, perhaps: not the user
        # asking for --setup to stop writing it.
        login.on = False
        page = build()

        page.startup.tray.toggle.click()

        assert login.set == []
        assert setup_desktop.load_tray_toggles(tmp_path) == {
            "startup": True, "tray": False, "recent": True,
        }

    def test_one_that_cannot_be_changed_says_so_and_goes_back(self, build, tmp_path, login):
        login.works = False
        page = build()

        page.startup.startup.toggle.click()

        assert page.failed == ["Snipux could not change whether it starts with the session."]
        assert page.startup.startup.value() is True
        assert setup_desktop.load_tray_toggles(tmp_path)["startup"] is True

    def test_recent_saves_needs_the_tray_icon(self, build, tmp_path):
        page = build()
        row = page.startup.recent

        page.startup.tray.toggle.click()

        assert not row.isEnabled()
        assert row.description.text() == "Needs the tray icon."
        assert setup_desktop.load_tray_toggles(tmp_path)["recent"] is True

        page.startup.tray.toggle.click()

        assert row.isEnabled()
        assert str(tokens.TRAY_SAVES) in row.description.text()

    def test_the_whole_row_flips_its_toggle(self, build, tmp_path):
        page = build()
        page.resize(700, page.sizeHint().height())
        page.grab()

        QTest.mouseClick(page.startup.recent, Qt.MouseButton.LeftButton, pos=QPoint(30, 20))

        assert setup_desktop.load_tray_toggles(tmp_path)["recent"] is False


def test_every_startup_toggle_there_is_does_something():
    # "Shutter sound" and "Save at native resolution" were toggles for a
    # year and nothing read either.
    assert [row[0] for row in tokens.TRAY_TOGGLES] == ["startup", "tray", "recent"]


class TestRecents:
    def test_shows_what_is_stored(self, build, tmp_path):
        setup_desktop.save_recents_style("stack", tmp_path)

        assert build().recents.value() == "stack"

    def test_picking_one_saves_it(self, build, tmp_path):
        page = build()

        page.recents.buttons["stack"].click()

        assert setup_desktop.load_recents_style(tmp_path) == "stack"
        assert page.saved == ["recents_style"]

    def test_every_style_has_a_card(self, build):
        assert list(build().recents.buttons) == [value for value, *_ in tokens.RECENTS_STYLES]


class TestAppearance:
    def test_every_accent_is_offered(self, build):
        assert list(build().accent.buttons) == [name for name, *_ in tokens.ACCENTS]

    def test_picking_an_accent_saves_it_and_names_it(self, build, tmp_path):
        page = build()
        try:
            page.accent.buttons["blue"].click()

            assert setup_desktop.load_accent(tmp_path) == "blue"
            assert page.saved == ["accent"]
            assert page.accent_row.description.text().endswith("Now: Blue.")
        finally:
            theme.apply(None)

    def test_every_language_is_offered(self, build):
        dropdown = build().language
        offered = [dropdown.itemData(i) for i in range(dropdown.count())]

        assert offered[0] == SYSTEM
        assert sorted(offered[1:]) == sorted(LANGUAGES)

    def test_picking_a_language_saves_it(self, build, tmp_path):
        page = build()

        page.language.set_value("de")
        page.language.changed.emit("de")

        assert setup_desktop.load_language(tmp_path) == "de"
        assert page.saved == ["language"]


class TestNotificationsAndUpdates:
    @pytest.mark.parametrize("row", ["confirmations", "check_updates", "count_usage"])
    def test_on_until_switched_off(self, build, tmp_path, row):
        page = build()
        assert getattr(page, row).value() is True

        getattr(page, row).toggle.click()

        assert getattr(setup_desktop, f"load_{row}")(tmp_path) is False
        assert page.saved == [row]
        assert getattr(build(), row).value() is False


def test_the_card_corner_is_picked_and_saved(build, tmp_path):
    page = build()
    assert page.corner.value() == "bottom_right"

    page.corner.buttons["top_centre"].click()

    assert setup_desktop.load_card_corner(tmp_path) == "top_centre"
    assert "Top centre" in page.card_corner.description.text()


def test_the_corner_is_greyed_with_the_notifications_off(build):
    page = build()

    page.confirmations.toggle.click()

    assert not page.card_corner.isEnabled()


def test_there_is_no_corner_to_pick_where_there_is_no_card(build, monkeypatch):
    monkeypatch.setattr(platform.current, "shows_result_card", lambda: False)

    assert build().card_corner.isHidden()

