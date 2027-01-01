"""The update channel: nightly builds numbered, ordered and offered.

No test here reaches the network: every release list is a fake handed to
the opener.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication

from snipux import platform, setup_desktop, updates
from snipux.app.updating import check as checking
from snipux.app.updating.check import UpdateChecker
from snipux.app.updating.status import UpdateStatus
from snipux.settings import kit
from snipux.settings.pages.updates import UpdatesPage
from snipux.settings.writer import Writer
from snipux.updates import versions


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


class TestVersions:
    @pytest.mark.parametrize(
        "older, newer",
        [
            ("1.16.0", "1.17.0.dev20261213"),
            ("1.17.0.dev20261213", "1.17.0"),
            ("1.17.0.dev20261213", "1.17.0.dev20261214"),
            ("1.16.9", "1.17.0.dev20261213"),
            ("1.17.0.dev20261231", "1.17.0"),
            ("1.17.0", "1.18.0.dev20270101"),
            ("v1.16.0", "1.17.0-nightly.20261213"),
        ],
    )
    def test_the_order(self, older, newer):
        assert versions.is_newer(newer, older)
        assert not versions.is_newer(older, newer)

    def test_both_spellings_of_a_nightly_are_the_same_version(self):
        assert not versions.is_newer("1.17.0-nightly.20261213", "1.17.0.dev20261213")
        assert not versions.is_newer("1.17.0.dev20261213", "1.17.0-nightly.20261213")

    def test_a_nightly_is_shown_as_one(self):
        assert versions.shown("1.17.0.dev20261213") == "1.17.0-nightly.20261213"

    def test_a_stable_version_is_shown_as_it_is(self):
        assert versions.shown("1.16.0") == "1.16.0"
        assert versions.shown("dev") == "dev"

    def test_the_title_spelling_is_stored_the_packaging_way(self):
        assert versions.canonical("1.17.0-nightly.20261213") == "1.17.0.dev20261213"
        assert versions.canonical("v1.16.0") == "1.16.0"
        assert versions.canonical("nightly") is None

    def test_which_are_nightlies(self):
        assert versions.is_nightly("1.17.0.dev20261213")
        assert versions.is_nightly("1.17.0-nightly.20261213")
        assert not versions.is_nightly("1.17.0")

    def test_a_nightly_s_release_numbers_are_its_own(self):
        assert updates.parse_version("1.17.0.dev20261213") == (1, 17, 0)


def _stable(version: str) -> dict:
    return {
        "tag_name": f"v{version}",
        "name": f"snipux {version}",
        "prerelease": False,
        "assets": [{"name": f"snipux-setup-{version}.exe",
                    "browser_download_url": f"https://x/{version}.exe"}],
    }


def _nightly(version: str, day: str) -> dict:
    return {
        "tag_name": f"nightly-{day}",
        "name": f"snipux {version}-nightly.{day}",
        "prerelease": True,
        "assets": [{"name": f"snipux-setup-{version}.dev{day}.exe",
                    "browser_download_url": f"https://x/{version}.dev{day}.exe"}],
    }


def _opener(listed: list[dict], asked: list[str] | None = None):
    def opener(url):
        if asked is not None:
            asked.append(url)
        if url == updates.RELEASES_URL:
            return json.dumps(listed).encode()
        stable = [body for body in listed if not body["prerelease"]]
        return json.dumps(stable[0]).encode()

    return opener


class TestTheNewestReleaseOnAChannel:
    def test_the_stable_channel_asks_for_the_latest_release_only(self):
        asked = []
        listed = [_nightly("1.17.0", "20261213"), _stable("1.16.0")]

        release = updates.fetch_newest_release("stable", _opener(listed, asked))

        assert release.version == "1.16.0"
        assert asked == [updates.LATEST_RELEASE_URL]

    def test_stable_releases_only(self):
        listed = [_stable("1.16.0"), _stable("1.15.1")]

        release = updates.fetch_newest_release("nightly", _opener(listed))

        assert release.version == "1.16.0"

    def test_a_nightly_newer_than_the_stable_release(self):
        asked = []
        listed = [_nightly("1.17.0", "20261214"), _nightly("1.17.0", "20261213"),
                  _stable("1.16.0")]

        release = updates.fetch_newest_release("nightly", _opener(listed, asked))

        assert release.version == "1.17.0.dev20261214"
        assert asked == [updates.RELEASES_URL]
        # The asset is named with the same number, so the platform finds it.
        assert release.asset("snipux-setup-1.17.0.dev20261214.exe")

    def test_a_stable_release_newer_than_the_nightlies(self):
        listed = [_stable("1.17.0"), _nightly("1.17.0", "20261213")]

        release = updates.fetch_newest_release("nightly", _opener(listed))

        assert release.version == "1.17.0"

    def test_a_draft_or_an_unreadable_one_is_passed_over(self):
        draft = {**_nightly("1.18.0", "20270101"), "draft": True}
        untitled = {**_nightly("1.19.0", "20270102"), "name": "snipux"}
        mistitled = {**_nightly("1.19.0", "20270103"), "name": "snipux 1.19.0"}
        listed = [draft, untitled, mistitled, "junk", _stable("1.16.0")]

        release = updates.fetch_newest_release("nightly", _opener(listed))

        assert release.version == "1.16.0"

    def test_an_answer_that_is_not_a_list(self):
        def opener(_url):
            return json.dumps({"message": "rate limited"}).encode()

        assert updates.fetch_newest_release("nightly", opener) is None

    def test_a_failed_request_says_why(self):
        reasons = []

        def refuse(_url):
            raise OSError("getaddrinfo failed")

        assert updates.fetch_newest_release("nightly", refuse, failed=reasons.append) is None
        assert reasons == [updates.OFFLINE]


class TestWhatIsOffered:
    @pytest.mark.parametrize(
        "candidate, current, channel, expected",
        [
            ("1.16.0", "1.15.1", "stable", True),
            ("1.16.0", "1.16.0", "stable", False),
            ("1.17.0.dev20261213", "1.16.0", "nightly", True),
            ("1.17.0.dev20261213", "1.17.0.dev20261213", "nightly", False),
            ("1.17.0", "1.17.0.dev20261213", "nightly", True),
            # Nightly to stable is not offered a lower stable on its own...
            ("1.16.0", "1.17.0.dev20261213", "nightly", False),
            # ...but is once it has switched back.
            ("1.16.0", "1.17.0.dev20261213", "stable", True),
            ("garbage", "1.17.0.dev20261213", "stable", False),
        ],
    )
    def test_should_offer(self, candidate, current, channel, expected):
        assert updates.should_offer(candidate, current, channel) is expected


class _Menu:
    def __init__(self):
        self.offered = []

    def offer_update(self, version):
        self.offered.append(version)

    def offer_update_check(self):
        pass


class TestTheCheckerFollowsTheChannel:
    @pytest.fixture
    def checker(self, monkeypatch):
        monkeypatch.setattr(
            platform.current, "update_asset_name", lambda version: f"snipux-setup-{version}.exe"
        )
        menu = _Menu()
        status = UpdateStatus(SimpleNamespace(say=lambda said: None))
        return SimpleNamespace(checker=UpdateChecker(menu, status), menu=menu, status=status)

    def _running(self, monkeypatch, version, channel):
        monkeypatch.setattr(checking, "__version__", version)
        setup_desktop.save_update_channel(channel)

    def test_switching_back_to_stable_offers_the_stable_release(self, checker, monkeypatch):
        self._running(monkeypatch, "1.17.0.dev20261213", "stable")
        stable = updates.fetch_newest_release("stable", _opener([_stable("1.16.0")]))

        checker.checker.on_checked(stable)

        assert checker.checker.available is stable
        assert checker.menu.offered == ["1.16.0"]

    def test_a_nightly_on_the_nightly_channel_is_not_offered_older_stable(
        self, checker, monkeypatch
    ):
        self._running(monkeypatch, "1.17.0.dev20261213", "nightly")

        checker.checker.on_checked(updates.Release(version="1.16.0"))

        assert checker.checker.available is None
        assert checker.status.standing.heading == "Snipux is up to date"

    def test_the_newer_nightly_is_offered(self, checker, monkeypatch):
        self._running(monkeypatch, "1.16.0", "nightly")
        listed = [_nightly("1.17.0", "20261213"), _stable("1.16.0")]
        release = updates.fetch_newest_release("nightly", _opener(listed))

        checker.checker.on_checked(release)

        assert checker.menu.offered == ["1.17.0.dev20261213"]
        assert "1.17.0-nightly.20261213" in checker.status.standing.heading

    def test_the_check_asks_on_the_chosen_channel(self, checker, monkeypatch):
        setup_desktop.save_update_channel("nightly")
        made = []

        class FakeCheck:
            class finished:
                @staticmethod
                def connect(_slot):
                    pass

            def __init__(self, opener=None, channel=None):
                made.append(channel)

            def start(self):
                pass

        monkeypatch.setattr(updates, "UpdateCheck", FakeCheck)

        checker.checker.check(quiet=True)

        assert made == ["nightly"]


class TestTheSetting:
    def test_stable_until_chosen(self, tmp_path):
        assert setup_desktop.load_update_channel(tmp_path) == "stable"

    def test_what_nobody_wrote_reads_as_stable(self, tmp_path):
        setup_desktop.save_update_channel("beta", tmp_path)

        assert setup_desktop.load_update_channel(tmp_path) == "stable"

    def test_nightly_is_kept(self, tmp_path):
        setup_desktop.save_update_channel("nightly", tmp_path)

        assert setup_desktop.load_update_channel(tmp_path) == "nightly"


class TestTheSettingsControl:
    @pytest.fixture(autouse=True)
    def no_login_entry(self, monkeypatch):
        monkeypatch.setattr(platform.current, "starts_at_login", lambda: False)
        monkeypatch.setattr(platform.current, "set_start_at_login", lambda enabled: True)

    def _page(self, tmp_path) -> UpdatesPage:
        writer = Writer(tmp_path)
        page = UpdatesPage(writer)
        page.saved = []
        writer.saved.connect(page.saved.append)
        return page

    def test_it_starts_on_stable(self, tmp_path):
        page = self._page(tmp_path)

        assert page.update_channel.value() == "stable"
        assert page.update_channel.buttons["stable"].isChecked()

    def test_picking_nightly_saves_it(self, tmp_path):
        page = self._page(tmp_path)

        page.update_channel.buttons["nightly"].click()

        assert setup_desktop.load_update_channel(tmp_path) == "nightly"
        assert page.saved == ["update_channel"]
        assert self._page(tmp_path).update_channel.value() == "nightly"

    def test_looking_by_itself_is_on_until_switched_off(self, tmp_path):
        page = self._page(tmp_path)
        assert page.check_updates.value() is True

        page.check_updates.toggle.click()

        assert setup_desktop.load_check_updates(tmp_path) is False
        assert page.saved == ["check_updates"]

    def test_it_says_what_nightly_means(self, tmp_path):
        page = self._page(tmp_path)
        [row] = [
            row for row in page.findChildren(kit.SettingRow)
            if row.isAncestorOf(page.update_channel)
        ]

        assert "untested" in row.description.text()
