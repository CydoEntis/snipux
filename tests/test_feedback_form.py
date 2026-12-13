from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from snipux.feedback import form

_COMPUTER = form.ThisComputer(
    version="1.17.0", os=form.GNOME, session=form.WAYLAND,
    system="Linux Ubuntu 24.04 LTS, desktop: ubuntu:GNOME, Qt 6.8.1",
)
_BUG_FORM = Path(__file__).parents[1] / ".github" / "ISSUE_TEMPLATE" / "bug.yml"


def _fields(url: str) -> dict[str, str]:
    return {name: values[0] for name, values in parse_qs(urlparse(url).query).items()}


class TestBugReportUrl:
    def test_it_opens_the_bug_form_on_the_snipux_repository(self):
        parts = urlparse(form.bug_report_url(_COMPUTER))

        assert (parts.scheme, parts.netloc, parts.path) == (
            "https", "github.com", "/CydoEntis/snipux/issues/new"
        )
        assert _fields(form.bug_report_url(_COMPUTER))["template"] == "bug.yml"

    def test_what_it_knows_fills_its_fields(self):
        fields = _fields(form.bug_report_url(_COMPUTER))

        assert fields == {
            "template": "bug.yml", "version": "1.17.0", "os": "Ubuntu/GNOME",
            "session": "Wayland", "system": _COMPUTER.system,
        }

    def test_what_it_cannot_tell_is_left_out(self):
        computer = form.ThisComputer("1.17.0", os="", session="", system="x")

        assert set(_fields(form.bug_report_url(computer))) == {"template", "version", "system"}

    def test_values_round_trip_through_the_encoding(self):
        system = "C:\\Users\\a b & c=d #e +f ü 🐛 / ?"
        computer = form.ThisComputer("1.0", form.WINDOWS_11, form.NO_SESSION, system)

        url = form.bug_report_url(computer)

        assert _fields(url)["system"] == system
        query = urlparse(url).query
        assert " " not in query and "#" not in query and "\n" not in query
        assert query.count("&") == 4

    def test_every_field_and_choice_it_fills_is_in_the_form(self):
        text = _BUG_FORM.read_text(encoding="utf-8")

        for field in (form.VERSION, form.OS, form.SESSION, form.SYSTEM, form.CRASH_LOG):
            assert f"id: {field}\n" in text
        for choice in (
            form.WINDOWS_11, form.WINDOWS_10, form.GNOME, form.KDE_PLASMA,
            form.HYPRLAND, form.OTHER_LINUX, form.WAYLAND, form.X11, form.NO_SESSION,
        ):
            assert f"- {choice}\n" in text


class TestCrashLog:
    def test_a_short_log_goes_in_whole(self):
        url = form.bug_report_url(_COMPUTER, "Traceback\nValueError: boom\n")

        assert _fields(url)["crash-log"] == "Traceback\nValueError: boom\n"

    def test_a_long_log_keeps_its_end_inside_the_budget(self):
        log = "".join(f"Traceback line {i} in C:\\Users\\cody\\x.py\n" for i in range(2000))

        url = form.bug_report_url(_COMPUTER, log)

        assert len(url) <= form.URL_BUDGET
        kept = _fields(url)["crash-log"]
        assert kept.endswith("Traceback line 1999 in C:\\Users\\cody\\x.py\n")
        assert kept.startswith("Traceback line ")
        assert "Traceback line 0 in" not in kept

    def test_a_tight_budget_is_kept_to(self):
        log = "".join(f"line {i}\n" for i in range(500))

        assert len(form.bug_report_url(_COMPUTER, log, budget=1000)) <= 1000

    def test_no_log_means_no_log_field(self):
        assert "crash-log" not in _fields(form.bug_report_url(_COMPUTER, "  \n"))

    def test_handled_failures_go_in_after_the_crash_log(self):
        url = form.bug_report_url(_COMPUTER, "Traceback\n", notes="Note: no shortcut\n")

        assert _fields(url)["crash-log"] == (
            "Traceback\n" + form.NOTES_HEADING + "Note: no shortcut\n"
        )

    def test_long_notes_leave_most_of_the_room_to_the_crash_log(self):
        crash = "".join(f"crash {n}\n" for n in range(5000))
        notes = "".join(f"note {n}\n" for n in range(5000))

        url = form.bug_report_url(_COMPUTER, crash, notes=notes)

        log = _fields(url)["crash-log"]
        assert len(url) <= form.URL_BUDGET
        assert "crash 4999\n" in log and "note 4999\n" in log
        assert log.count("crash ") > log.count("note ")


class TestLogTail:
    def test_it_keeps_whole_lines_from_the_end(self):
        text = "first line\nsecond line\nthird line\n"

        tail = form.log_tail(text, len(quote("second line\nthird line\n", safe="")))

        assert tail == "second line\nthird line\n"

    def test_a_line_that_does_not_fit_is_dropped_not_cut(self):
        assert form.log_tail("aaaa\nbb\n", len("bb\n") + 2) == "bb\n"

    def test_a_log_with_no_trailing_newline_still_ends_on_one(self):
        assert form.log_tail("one\ntwo", 1000) == "one\ntwo\n"

    def test_no_room_means_no_tail(self):
        assert form.log_tail("too long for this\n", 3) == ""


def test_the_idea_form_has_a_link_of_its_own():
    assert form.idea_url() == "https://github.com/CydoEntis/snipux/issues/new?template=idea.yml"
