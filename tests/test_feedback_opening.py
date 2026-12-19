from urllib.parse import parse_qs, urlparse

import pytest
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication

from snipux.feedback import about, form, opening

_COMPUTER = form.ThisComputer("1.17.0", "linux", "Linux, Qt")


def _log_field(url: str) -> str:
    return parse_qs(urlparse(url).fragment).get("log", [""])[0]


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def computer(monkeypatch):
    monkeypatch.setattr(about, "this_computer", lambda: _COMPUTER)


@pytest.fixture
def opened(monkeypatch):
    urls = []
    monkeypatch.setattr(
        QDesktopServices, "openUrl", lambda url: not urls.append(bytes(url.toEncoded()).decode())
    )
    return urls


@pytest.fixture
def logs(tmp_path):
    (tmp_path / "crash.log").write_text("--- boom\nValueError\n", encoding="utf-8")
    (tmp_path / "snipux.log").write_text("Note: could not bind\n", encoding="utf-8")
    return tmp_path


class TestSendFeedback:
    def test_it_leaves_the_kind_to_the_person(self, tmp_path, opened):
        url = opening.send_feedback(tmp_path / "crash.log")

        assert "kind" not in parse_qs(urlparse(url).fragment)

    def test_yes_includes_both_logs(self, logs, opened, monkeypatch):
        monkeypatch.setattr(opening, "ask_to_include_log", lambda: True)

        url = opening.send_feedback(logs / "crash.log", logs / "snipux.log")

        assert opened == [url]
        assert "ValueError" in _log_field(url)
        assert "Note: could not bind" in _log_field(url)

    def test_no_leaves_both_out(self, logs, opened, monkeypatch):
        monkeypatch.setattr(opening, "ask_to_include_log", lambda: False)

        url = opening.send_feedback(logs / "crash.log", logs / "snipux.log")

        assert opened == [url] == [form.feedback_url(_COMPUTER)]

    def test_no_log_opens_without_asking(self, tmp_path, opened, monkeypatch):
        monkeypatch.setattr(opening, "ask_to_include_log", lambda: pytest.fail("asked"))

        url = opening.send_feedback(tmp_path / "crash.log")

        assert opened == [url] == [form.feedback_url(_COMPUTER)]

    def test_an_empty_log_opens_without_asking(self, tmp_path, opened, monkeypatch):
        (tmp_path / "crash.log").write_text("\n  \n", encoding="utf-8")
        monkeypatch.setattr(opening, "ask_to_include_log", lambda: pytest.fail("asked"))

        opening.send_feedback(tmp_path / "crash.log")

        assert len(opened) == 1

    def test_the_question_mentions_the_user_name(self, monkeypatch):
        seen = {}

        def question(_parent, _title, text, *_args):
            seen["text"] = text
            return opening.QMessageBox.StandardButton.No

        monkeypatch.setattr(opening.QMessageBox, "question", question)

        assert opening.ask_to_include_log() is False
        assert "user name" in seen["text"]


class TestReportCrash:
    def test_it_opens_a_bug_report_with_the_crash_log_without_asking(self, logs, opened, monkeypatch):
        monkeypatch.setattr(opening, "ask_to_include_log", lambda: pytest.fail("asked"))

        url = opening.report_crash(logs / "crash.log")

        assert opened == [url] == [
            form.feedback_url(_COMPUTER, "--- boom\nValueError\n", kind=form.BUG)
        ]

    def test_it_never_adds_snipux_log(self, logs, opened):
        url = opening.report_crash(logs / "crash.log")

        assert "could not bind" not in url

    def test_a_long_log_keeps_its_traceback_under_the_limit(self, tmp_path, opened):
        lines = [f"--- 2026-12-13 snipux 1.17.0 entry {n}\n" for n in range(3000)]
        (tmp_path / "crash.log").write_text("".join(lines) + "ZeroDivisionError\n", "utf-8")

        url = opening.report_crash(tmp_path / "crash.log")

        assert len(url) <= form.URL_BUDGET
        assert _log_field(url).endswith("entry 2999\nZeroDivisionError\n")

    def test_with_no_log_it_still_opens_the_page(self, tmp_path, opened):
        url = opening.report_crash(tmp_path / "crash.log")

        assert opened == [url] == [form.feedback_url(_COMPUTER, kind=form.BUG)]


def test_with_no_browser_the_link_is_on_the_clipboard(tmp_path, monkeypatch):
    told = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: False)
    monkeypatch.setattr(opening, "tell_the_link_was_copied", lambda: told.append(True))

    url = opening.send_feedback(tmp_path / "crash.log")

    assert QApplication.clipboard().text() == url
    assert told == [True]
