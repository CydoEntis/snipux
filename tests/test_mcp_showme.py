"""`ask_user_to_snip` and `copy_to_clipboard`: what the running Snipux is asked
for, with a stand-in for it -- no resident is reached, and none is started."""

from __future__ import annotations

from pathlib import Path

from mcp_support import call, picture_in, qapp, solid_picture, tools, words_in  # noqa: F401
from snipux.app import ask_line
from snipux.app.ask_line import Asked
from snipux.app.transport import Delivery
from snipux.mcp.tools import Resident
from snipux.mcp.tools.showme import ASK_SECONDS


class Snipux:
    """The resident's socket as the tools see it: answers set by the test,
    and a record of what was asked. Not running until started, if `running`
    is False."""

    def __init__(self, asked=None, delivery=Delivery.ACKNOWLEDGED, running=True, comes_up=True):
        self.asked = asked or Asked(ask_line.CANCELLED, acked=True)
        self.delivery = delivery
        self.running = running
        self.comes_up = comes_up
        self.prompts: list[tuple[str, float]] = []
        self.copied: list[Path] = []
        self.started: list[tuple[list[str], Path]] = []
        self.waited: list[float] = []

    def send_ask_request(self, prompt, seconds):
        self.prompts.append((prompt, seconds))
        return self.asked if self.running else Asked(ask_line.UNREACHABLE)

    def send_copy_request(self, path):
        self.copied.append(path)
        return self.delivery if self.running else Delivery.UNREACHABLE

    def is_answering(self):
        return self.running

    def start(self, command, folder):
        self.started.append((command, folder))
        self.running = self.comes_up
        return True

    def resident(self) -> Resident:
        return Resident(
            transport=lambda: self,
            find_launcher=lambda: (["/opt/snipux/snipuxw"], Path("/opt/snipux")),
            start=self.start,
            wait=self.waited.append,
        )


def asked_for(snipux: Snipux, **arguments) -> dict:
    return call(tools(resident=snipux.resident()), "ask_user_to_snip", **arguments)


class TestAskingForASnip:
    def test_what_the_user_took_comes_back_as_a_picture_and_its_path(self, tmp_path):
        shot = solid_picture(tmp_path / "snip.png", 300, 120, "#336699")
        snipux = Snipux(Asked(ask_line.TAKEN, path=shot, acked=True))

        result = asked_for(snipux, prompt="Show me the error")

        assert result["isError"] is False
        assert picture_in(result).size().width() == 300
        assert str(shot) in words_in(result)
        assert snipux.prompts == [("Show me the error", ASK_SECONDS)]

    def test_a_wide_one_is_shown_smaller_and_says_so(self, tmp_path):
        shot = solid_picture(tmp_path / "snip.png", 1000, 100)
        snipux = Snipux(Asked(ask_line.TAKEN, path=shot, acked=True))

        result = asked_for(snipux, max_width=500)

        assert picture_in(result).width() == 500
        assert "scaled down" in words_in(result)

    def test_a_cancelled_snip_says_so_and_is_no_error(self):
        result = asked_for(Snipux())

        assert result["isError"] is False
        assert "cancelled" in words_in(result)

    def test_the_prompt_is_one_line(self):
        snipux = Snipux()

        asked_for(snipux, prompt="  Show me\n the   error ")

        assert snipux.prompts[0][0] == "Show me the error"

    def test_a_prompt_too_long_to_show_is_refused_before_anything_is_asked(self):
        snipux = Snipux()

        result = asked_for(snipux, prompt="x" * 201)

        assert result["isError"] is True
        assert snipux.prompts == []

    def test_why_it_could_not_be_taken_is_passed_on(self):
        snipux = Snipux(Asked(ask_line.FAILED, reason="The user is recording.", acked=True))

        result = asked_for(snipux)

        assert result["isError"] is True
        assert words_in(result) == "The user is recording."

    def test_an_older_snipux_is_to_be_updated(self):
        result = asked_for(Snipux(Asked(ask_line.OLD)))

        assert result["isError"] is True
        assert "update Snipux" in words_in(result)

    def test_a_user_who_never_finishes_is_given_up_on(self):
        result = asked_for(Snipux(Asked(ask_line.TIMED_OUT, acked=True)))

        assert result["isError"] is True
        assert "did not finish" in words_in(result)

    def test_with_none_running_snipux_is_started_and_asked_again(self):
        snipux = Snipux(running=False)

        result = asked_for(snipux)

        assert result["isError"] is False
        assert snipux.started == [(["/opt/snipux/snipuxw"], Path("/opt/snipux"))]
        assert len(snipux.prompts) == 2

    def test_one_that_never_comes_up_is_said_so(self):
        snipux = Snipux(running=False, comes_up=False)

        result = asked_for(snipux)

        assert result["isError"] is True
        assert "did not answer" in words_in(result)
        assert len(snipux.prompts) == 1
        assert snipux.waited


def copied(snipux: Snipux, path) -> dict:
    return call(tools(resident=snipux.resident()), "copy_to_clipboard", path=str(path))


class TestCopying:
    def test_a_picture_goes_to_the_running_snipux_by_its_whole_path(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        solid_picture(tmp_path / "shot.png")
        snipux = Snipux()

        result = copied(snipux, "shot.png")

        assert result["isError"] is False
        assert snipux.copied == [(tmp_path / "shot.png").resolve()]
        assert "picture" in words_in(result)

    def test_a_recording_is_copied_as_the_file(self, tmp_path):
        video = tmp_path / "take.mp4"
        video.write_bytes(b"\0" * 10)

        result = copied(Snipux(), video)

        assert "as a file" in words_in(result)

    def test_with_none_running_snipux_is_started_and_asked_again(self, tmp_path):
        snipux = Snipux(running=False)

        result = copied(snipux, solid_picture(tmp_path / "shot.png"))

        assert result["isError"] is False
        assert len(snipux.copied) == 2 and snipux.started

    def test_an_older_snipux_is_to_be_updated(self, tmp_path):
        result = copied(Snipux(delivery=Delivery.IGNORED), solid_picture(tmp_path / "a.png"))

        assert result["isError"] is True
        assert "update Snipux" in words_in(result)

    def test_what_snipux_cannot_open_is_refused_before_anything_is_sent(self, tmp_path):
        notes = tmp_path / "notes.txt"
        notes.write_text("hello")
        snipux = Snipux()

        result = copied(snipux, notes)

        assert result["isError"] is True
        assert snipux.copied == []
