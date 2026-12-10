"""The chooser's flags: Hide sensitive and the recorded pointer."""

from __future__ import annotations

from PySide6.QtGui import QFontMetricsF

from snipux.chooser import Chooser
from snipux.chooser.painting import chooser_font
from snipux.design import tokens
from tests.chooser_support import FONT, click, hover
# Fixtures: pytest finds them by name in the module that uses them.
from tests.chooser_support import _no_windows_left_behind, qapp  # noqa: F401


class TestTheHideSensitiveFlag:
    def test_it_is_off_by_default(self):
        assert Chooser(parent=None).hide_sensitive is False

    def test_seeding_it_does_not_emit(self):
        chooser = Chooser(parent=None)
        fired = []
        chooser.hideSensitiveChanged.connect(fired.append)

        chooser.set_hide_sensitive(True)

        assert chooser.hide_sensitive is True
        assert fired == []

    def test_clicking_it_flips_and_announces(self):
        chooser = Chooser(parent=None)
        fired = []
        chooser.hideSensitiveChanged.connect(fired.append)

        click(chooser.row.hide_flag)
        click(chooser.row.hide_flag)

        assert fired == [True, False]
        assert chooser.hide_sensitive is False

    def test_it_does_not_change_the_mode(self):
        chooser = Chooser(parent=None)

        click(chooser.row.hide_flag)

        assert chooser.mode == "Region"

    def test_it_is_the_eye_with_a_strike_never_the_blur_droplet(self):
        glyph = Chooser(parent=None).row.hide_flag._glyph

        assert glyph == "eyeOff"
        assert glyph != "blur"

    def test_it_shares_a_well_with_delay_as_the_kinds_share_theirs(self):
        row = Chooser(parent=None).row

        assert row.hide_flag.parent() is row.flag_well
        assert row.delay_flag.parent() is row.flag_well
        assert row.stills.parent() is row.kind_well
        assert row.record.parent() is row.kind_well

    def test_it_is_hidden_on_the_record_side_and_comes_back(self):
        # Recognition reads a frozen frame, and a recording has none.
        chooser = Chooser(parent=None)

        chooser.set_kind("record")
        assert chooser.row.hide_flag.isHidden()

        chooser.set_kind("stills")
        assert not chooser.row.hide_flag.isHidden()

    def test_its_tooltip_and_hint_say_what_it_covers(self):
        chooser = Chooser(parent=None)
        hover(chooser.row.hide_flag)
        assert chooser.hint.text == tokens.HIDE_SENSITIVE_HINT[False]
        assert chooser.row.hide_flag.toolTip() == tokens.HIDE_SENSITIVE_HINT[False]

        chooser.set_hide_sensitive(True)

        assert chooser.hint.text == tokens.HIDE_SENSITIVE_HINT[True]
        assert chooser.row.hide_flag.toolTip() == tokens.HIDE_SENSITIVE_HINT[True]

    def test_leaving_it_restores_the_modes_own_hint(self):
        chooser = Chooser(parent=None)
        hover(chooser.row.hide_flag)

        hover(chooser.row.hide_flag, hovered=False)

        assert chooser.hint.text == tokens.MODE_NEXT_STEP["Region"]

    def test_both_hints_fit_the_pill_without_eliding(self):
        # The pill sizes itself to its text, and the row is centred on one
        # monitor -- a hint wider than the narrowest sane screen would hang
        # off it.
        metrics = QFontMetricsF(chooser_font(FONT.HINT))
        for state, text in tokens.HIDE_SENSITIVE_HINT.items():
            width = metrics.horizontalAdvance(text)
            assert width <= 420, f"hide-sensitive hint for {state} is {width:.0f}px: {text!r}"


class TestHideSensitiveWhenTextCannotBeRead:
    """Greyed with a reason, not hidden: a missing feature should not look
    like a broken one."""

    def test_available_until_told_otherwise(self):
        assert Chooser(parent=None).hide_sensitive_available is True

    def test_an_unavailable_flag_ignores_clicks(self):
        chooser = Chooser(parent=None)
        chooser.set_hide_sensitive_available(False, "Windows only for now")
        fired = []
        chooser.hideSensitiveChanged.connect(fired.append)

        click(chooser.row.hide_flag)

        assert fired == []
        assert chooser.hide_sensitive is False

    def test_hovering_an_unavailable_flag_says_why(self):
        chooser = Chooser(parent=None)
        chooser.set_hide_sensitive_available(False, "Windows only for now")

        hover(chooser.row.hide_flag)

        assert chooser.hint.text == "Windows only for now"
        assert chooser.row.hide_flag.toolTip() == "Windows only for now"

    def test_it_stays_on_the_row(self):
        chooser = Chooser(parent=None)

        chooser.set_hide_sensitive_available(False, "Windows only for now")

        assert not chooser.row.hide_flag.isHidden()

    def test_it_can_become_available_again(self):
        chooser = Chooser(parent=None)
        chooser.set_hide_sensitive_available(False, "nope")

        chooser.set_hide_sensitive_available(True)
        click(chooser.row.hide_flag)

        assert chooser.hide_sensitive is True


class TestRecordingThePointer:
    """The record side's own flag. It was a Settings switch only, which is
    the home docs/design/pre-snip-chooser.md already rejected once for the
    Last-region preference: "a preference nobody finds is a preference
    nobody has". The row is where the decision is being made.
    """

    def test_it_is_only_on_the_record_side(self):
        chooser = Chooser(parent=None)

        assert not chooser.row.cursor_flag.isVisibleTo(chooser.row)

        chooser.set_kind("record")

        assert chooser.row.cursor_flag.isVisibleTo(chooser.row)

    def test_hide_sensitive_is_the_stills_sides_equivalent(self):
        # The two never show at once: one asks about a frozen frame, the
        # other about a moving one.
        chooser = Chooser(parent=None)
        chooser.set_kind("record")

        assert not chooser.row.hide_flag.isVisibleTo(chooser.row)

    def test_clicking_it_reports_the_new_state(self):
        chooser = Chooser(parent=None)
        chooser.set_kind("record")
        chooser.set_record_cursor(True)
        reported = []
        chooser.recordCursorChanged.connect(reported.append)

        click(chooser.row.cursor_flag)

        assert reported == [False]
        assert chooser.record_cursor is False

    def test_seeding_it_never_reports(self):
        # Being told what the stored value is is not a change to it -- the
        # same split every other control on this row keeps.
        chooser = Chooser(parent=None)
        reported = []
        chooser.recordCursorChanged.connect(reported.append)

        chooser.set_record_cursor(True)

        assert reported == []
        assert chooser.record_cursor is True

    def test_where_the_platform_cannot_honour_it_the_flag_is_greyed(self):
        chooser = Chooser(parent=None)
        chooser.set_kind("record")

        chooser.set_record_cursor_available(False, "Windows records whatever it shows")

        assert not chooser.row.cursor_flag.is_available()

    def test_a_greyed_flag_refuses_the_click_rather_than_lying(self):
        chooser = Chooser(parent=None)
        chooser.set_kind("record")
        chooser.set_record_cursor(True)
        chooser.set_record_cursor_available(False, "Windows records whatever it shows")
        reported = []
        chooser.recordCursorChanged.connect(reported.append)

        click(chooser.row.cursor_flag)

        assert reported == []
        assert chooser.record_cursor is True

    def test_the_hint_pill_carries_the_reason_it_is_greyed(self):
        # The handoff's rule: an option that cannot work says why. A switch
        # that silently does nothing is what Settings had on Windows.
        chooser = Chooser(parent=None)
        chooser.set_kind("record")
        chooser.set_record_cursor_available(False, "Windows records whatever it shows")

        hover(chooser.row.cursor_flag)

        assert "Windows records whatever it shows" in chooser.hint.text

    def test_the_hint_pill_says_what_a_click_would_do(self):
        chooser = Chooser(parent=None)
        chooser.set_kind("record")
        chooser.set_record_cursor(True)

        hover(chooser.row.cursor_flag)

        assert chooser.hint.text == tokens.RECORD_CURSOR_HINT[True]
