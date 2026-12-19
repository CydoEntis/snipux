from urllib.parse import parse_qs, urlparse

import pytest
from PySide6.QtWidgets import QApplication

from snipux import __version__, platform
from snipux.usage import ping


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def _query(url: str) -> dict[str, list[str]]:
    return parse_qs(urlparse(url).query)


class TestPingUrl:
    def test_it_asks_snipux_com_and_names_four_things_only(self):
        url = ping.ping_url("1.17.0", "windows", "stable", "installer")

        assert url.startswith("https://snipux.com/api/ping?")
        assert _query(url) == {
            "v": ["1.17.0"], "os": ["windows"], "ch": ["stable"], "k": ["installer"],
        }

    def test_this_copy_names_its_version_os_and_build(self, monkeypatch):
        monkeypatch.setattr(platform, "os_name", lambda: "Linux")
        monkeypatch.setattr(platform.current, "build_kind", lambda: "appimage")

        query = _query(ping.this_ping_url("nightly"))

        assert query == {
            "v": [__version__], "os": ["linux"], "ch": ["nightly"], "k": ["appimage"],
        }


class TestSendPing:
    @pytest.mark.parametrize("status, counted", [(204, True), (200, True), (302, False)])
    def test_only_a_2xx_counts(self, status, counted):
        assert ping.send_ping("https://snipux.com/api/ping?v=1", lambda url: status) is counted

    @pytest.mark.parametrize("error", [OSError("offline"), ValueError("bad status")])
    def test_a_failure_is_quiet(self, error):
        def opener(url):
            raise error

        assert ping.send_ping("https://snipux.com/api/ping?v=1", opener) is False

    def test_a_test_never_reaches_the_network(self):
        # tests/conftest.py answers for the real opener, as if offline.
        assert ping.send_ping("https://snipux.com/api/ping?v=1") is False
