from urllib.parse import parse_qs, quote_plus, urlparse

from snipux.feedback import form

_COMPUTER = form.ThisComputer(
    version="1.17.0", os="linux",
    system="Linux Ubuntu 24.04 LTS, desktop: ubuntu:GNOME, Qt 6.8.1",
)


def _fields(url: str) -> dict[str, str]:
    # What the page's `URLSearchParams` reads: the fragment, a space as `+`.
    return {name: values[0] for name, values in parse_qs(urlparse(url).fragment).items()}


class TestFeedbackUrl:
    def test_it_opens_the_feedback_page_on_snipux_com(self):
        parts = urlparse(form.feedback_url(_COMPUTER))

        assert (parts.scheme, parts.netloc, parts.path) == ("https", "snipux.com", "/feedback")

    def test_everything_goes_in_the_fragment_never_the_query(self):
        url = form.feedback_url(_COMPUTER, "Traceback\n", kind=form.BUG)

        assert urlparse(url).query == ""
        assert url.startswith("https://snipux.com/feedback#")

    def test_what_it_knows_fills_its_fields(self):
        fields = _fields(form.feedback_url(_COMPUTER))

        assert fields == {"v": "1.17.0", "os": "linux", "system": _COMPUTER.system}

    def test_a_crash_report_is_a_bug(self):
        assert _fields(form.feedback_url(_COMPUTER, kind=form.BUG))["kind"] == "bug"

    def test_what_it_cannot_tell_is_left_out(self):
        computer = form.ThisComputer("1.17.0", os="", system="x")

        assert set(_fields(form.feedback_url(computer))) == {"v", "system"}

    def test_values_round_trip_through_the_encoding(self):
        system = "C:\\Users\\a b & c=d #e +f ü 🐛 / ?"
        computer = form.ThisComputer("1.0", "windows", system)

        url = form.feedback_url(computer)

        assert _fields(url)["system"] == system
        fragment = urlparse(url).fragment
        assert " " not in fragment and "#" not in fragment and "\n" not in fragment
        assert fragment.count("&") == 2


class TestLog:
    def test_a_short_log_goes_in_whole(self):
        url = form.feedback_url(_COMPUTER, "Traceback\nValueError: boom\n")

        assert _fields(url)["log"] == "Traceback\nValueError: boom\n"

    def test_a_long_log_keeps_its_end_inside_the_budget(self):
        log = "".join(f"Traceback line {i} in C:\\Users\\cody\\x.py\n" for i in range(2000))

        url = form.feedback_url(_COMPUTER, log)

        assert len(url) <= form.URL_BUDGET
        kept = _fields(url)["log"]
        assert kept.endswith("Traceback line 1999 in C:\\Users\\cody\\x.py\n")
        assert kept.startswith("Traceback line ")
        assert "Traceback line 0 in" not in kept

    def test_a_tight_budget_is_kept_to(self):
        log = "".join(f"line {i}\n" for i in range(500))

        assert len(form.feedback_url(_COMPUTER, log, budget=1000)) <= 1000

    def test_no_log_means_no_log_field(self):
        assert "log" not in _fields(form.feedback_url(_COMPUTER, "  \n"))

    def test_handled_failures_go_in_after_the_crash_log(self):
        url = form.feedback_url(_COMPUTER, "Traceback\n", notes="Note: no shortcut\n")

        assert _fields(url)["log"] == (
            "Traceback\n" + form.NOTES_HEADING + "Note: no shortcut\n"
        )

    def test_long_notes_leave_most_of_the_room_to_the_crash_log(self):
        crash = "".join(f"crash {n}\n" for n in range(5000))
        notes = "".join(f"note {n}\n" for n in range(5000))

        url = form.feedback_url(_COMPUTER, crash, notes=notes)

        log = _fields(url)["log"]
        assert len(url) <= form.URL_BUDGET
        assert "crash 4999\n" in log and "note 4999\n" in log
        assert log.count("crash ") > log.count("note ")


class TestLogTail:
    def test_it_keeps_whole_lines_from_the_end(self):
        text = "first line\nsecond line\nthird line\n"

        tail = form.log_tail(text, len(quote_plus("second line\nthird line\n", safe="")))

        assert tail == "second line\nthird line\n"

    def test_a_line_that_does_not_fit_is_dropped_not_cut(self):
        assert form.log_tail("aaaa\nbb\n", len("bb\n") + 2) == "bb\n"

    def test_a_log_with_no_trailing_newline_still_ends_on_one(self):
        assert form.log_tail("one\ntwo", 1000) == "one\ntwo\n"

    def test_no_room_means_no_tail(self):
        assert form.log_tail("too long for this\n", 3) == ""
