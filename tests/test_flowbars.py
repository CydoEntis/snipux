"""The capture flow's recording bar, stages 5 and 6 of docs/design/flow.

View only -- nothing here is wired to a recorder, and nothing in this file
should call into `recording` or any platform registry. What it covers:
the three states, what each shows, and that the chrome between groups
appears only when it separates something.

`grab()` runs a full `paintEvent` into an offscreen pixmap without showing
anything, which is CLAUDE.md's preferred way to test painting code and the
only way to assert on it under QT_QPA_PLATFORM=offscreen.
"""

import pytest
from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QImage, QRegion
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from snipux import design
from snipux.design import tokens
from snipux.flowbars import CountdownNumeral, FlowMenu, RecordingBar


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def bar():
    widget = RecordingBar()
    yield widget
    widget.close()


def _click(widget):
    QTest.mouseClick(
        widget,
        Qt.MouseButton.LeftButton,
        pos=QPoint(widget.width() // 2, widget.height() // 2),
    )


class TestTheStates:
    def test_every_state_is_exactly_one_row_tall(self, bar):
        # ROW_H is "6 pad + 28 control + 6 pad + 2x1px border". The border's
        # pixel is easy to leave out of the margins, which gives a 40px bar
        # against a 42px token and makes every placement measured from it
        # two pixels wrong.
        for setup in (
            lambda: bar.set_live("0:12", size="1280x720"),
            bar.set_saving,
            lambda: bar.set_done("00:27 - 11.3 MB - webm"),
        ):
            setup()
            # `deviceIndependentSize()`, not `height()`: grab() hands back
            # PHYSICAL pixels, so at 1.5x scaling a correct 42px bar
            # measures 63 and the token comparison fails on a machine whose
            # display is scaled rather than on a bug.
            height = bar.grab().deviceIndependentSize().height()
            assert round(height) == tokens.FlowMetric.ROW_H, bar.state()

    def test_each_state_reports_itself(self, bar):
        assert bar.state() == RecordingBar.LIVE
        bar.set_saving()
        assert bar.state() == RecordingBar.SAVING
        bar.set_done("00:27")
        assert bar.state() == RecordingBar.DONE
        bar.set_discarded("Recording discarded")
        assert bar.state() == RecordingBar.DISCARDED


def _shown(bar):
    """The controls on show. `isHidden()` rather than `isVisible()`: a child
    of a window that was never shown is not visible whatever its own flag
    says."""
    named = (
        "clock", "meter", "pause_button", "stop_button", "summary", "discard_button",
    )
    return {name for name in named if not getattr(bar, name).isHidden()}


class TestWhatEachStateShows:
    def test_live_shows_the_clock_the_meter_pause_stop_and_discard(self, bar):
        bar.set_live("0:12", size="1280x720")

        assert _shown(bar) == {
            "clock", "meter", "pause_button", "stop_button", "discard_button",
        }
        assert bar.clock_text() == "0:12"
        assert bar.clock.toolTip() == "1280x720"

    def test_done_shows_the_summary_and_a_way_to_throw_it_away(self, bar):
        bar.set_done("00:27 - 11.3 MB - webm")

        assert bar.summary.text() == "00:27 - 11.3 MB - webm"
        assert _shown(bar) == {"summary", "discard_button"}

    def test_saving_says_so_and_offers_nothing_to_press(self, bar):
        # Between Stop and the file landing the recorder is finishing the
        # file, and a bar still reading "0:12" with a Stop button asks for a
        # second press.
        bar.set_live("0:12", size="1280x720")

        bar.set_saving()

        assert bar.summary.text() == "Saving…"
        assert _shown(bar) == {"summary"}

    def test_discarded_only_says_so(self, bar):
        bar.set_discarded("Recording discarded")

        assert bar.summary.text() == "Recording discarded"
        assert _shown(bar) == {"summary"}

    def test_a_press_while_saving_stops_nothing(self, bar):
        fired = []
        bar.stopClicked.connect(lambda: fired.append("stop"))
        bar.set_saving()

        bar.stop_button.click()

        assert fired == []

    @pytest.mark.parametrize(
        "name, signal",
        [
            ("stop_button", "stopClicked"),
            ("pause_button", "pauseClicked"),
            ("discard_button", "discardClicked"),
        ],
    )
    def test_each_control_reports_its_click(self, bar, name, signal):
        fired = []
        getattr(bar, signal).connect(lambda: fired.append(True))

        _click(getattr(bar, name))

        assert fired == [True]

    def test_the_stop_button_names_the_shortcut_that_stops_it_too(self, bar):
        bar.set_stop_key("Ctrl Shift R")

        assert bar.stop_button.tip_key == "Ctrl Shift R"


class TestTheLevelMeter:
    def test_it_is_flat_until_there_is_a_reading(self, bar):
        assert bar.meter.levels is None
        assert len(set(bar.meter.bar_heights())) == 1

    def test_louder_is_taller(self, bar):
        bar.set_levels([0.0, 0.5, 1.0])

        quiet, middle, loud = bar.meter.bar_heights()[-3:]
        assert quiet < middle < loud

    def test_losing_the_reading_makes_it_flat_again(self, bar):
        bar.set_levels([1.0] * 6)

        bar.set_levels(None)

        assert len(set(bar.meter.bar_heights())) == 1

    def test_a_pause_flattens_it_and_readings_wait_for_the_resume(self, bar):
        bar.set_levels([1.0] * 6)

        bar.set_paused("0:12", "0:03")
        bar.set_levels([1.0] * 6)

        assert bar.meter.levels is None

    @pytest.mark.parametrize("source", [key for key, *_ in tokens.AUDIO_SOURCES])
    def test_hovering_it_says_what_is_being_recorded(self, bar, source):
        labels = {key: label for key, _icon, label, _note in tokens.AUDIO_SOURCES}

        bar.set_audio(source)

        assert labels[source] in bar.meter.toolTip()

    def test_where_no_sound_can_be_recorded_it_says_why(self, bar):
        bar.set_audio_unavailable("No sound on this desktop")

        assert bar.meter.toolTip() == "No sound on this desktop"


class TestPause:
    """#87: whether a click on this control does anything is
    `RecordingBackend.can_pause`, answered by `app` and applied here
    through `set_pause_enabled`.
    """

    def _pauses(self, bar):
        fired = []
        bar.pauseClicked.connect(lambda: fired.append(True))
        return fired

    def test_a_disabled_control_stays_visible_inert_and_says_why(self, bar):
        bar.set_pause_enabled(False, "This recorder cannot pause")
        fired = self._pauses(bar)

        _click(bar.pause_button)
        QTest.keyClick(bar, Qt.Key.Key_Space)

        assert not bar.pause_button.isHidden()
        assert bar.pause_button.tip_text == "This recorder cannot pause"
        assert fired == []

    def test_space_pauses_too(self, bar):
        fired = self._pauses(bar)

        QTest.keyClick(bar, Qt.Key.Key_Space)

        assert fired == [True]

    def test_space_does_nothing_once_it_is_saving(self, bar):
        bar.set_saving()
        fired = self._pauses(bar)

        QTest.keyClick(bar, Qt.Key.Key_Space)

        assert fired == []

    def test_a_paused_bar_stops_looking_live(self, bar):
        # Red is what says "live".
        bar.set_live("0:12")
        live = bar.clock.dot_colour()

        bar.set_paused("0:12", "0:03")
        assert bar.is_paused()
        assert bar.clock.dot_colour() != live

        bar.set_live("0:12")
        assert not bar.is_paused()
        assert bar.clock.dot_colour() == live

    def test_pause_becomes_resume_and_the_clock_freezes(self, bar):
        bar.set_live("0:12")

        bar.set_paused("0:12", "0:03")

        assert bar.pause_button.tip_text == "Resume · 0:03"
        assert bar.pause_button.icon_name == "play"
        assert bar.clock_text() == "0:12"
        # Still the live state: Stop and Discard work as they did.
        assert bar.state() == RecordingBar.LIVE

    def test_resuming_puts_pause_back(self, bar):
        bar.set_paused("0:12", "0:03")

        bar.set_live("0:15")

        assert bar.pause_button.tip_text == "Pause"
        assert bar.pause_button.icon_name == "pause"


class TestTheBarsOwnChrome:
    def test_with_nothing_to_blur_the_fill_hides_what_is_behind_it(self, bar):
        # 93% let a window title on the desktop show through the bar as a
        # ghost of some other control. With no frozen frame to blur, the
        # fill is the glass fallback's instead.
        bar.set_live("0:12")
        bar.adjustSize()
        image = QImage(bar.size(), QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        bar.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawWindowBackground)

        # A point of bare fill: on the bar's own padding.
        alpha = image.pixelColor(3, bar.height() // 2).alphaF()

        assert alpha >= tokens.BarColor.FALLBACK_BG_ALPHA - 0.01


class TestCountdownNumeral:
    def test_it_is_a_120px_circle(self):
        numeral = CountdownNumeral()
        try:
            # Logical pixels -- see the note in
            # TestTheFourStates.test_every_state_is_exactly_one_row_tall.
            size = numeral.grab().deviceIndependentSize()
            assert round(size.width()) == 120
            assert round(size.height()) == 120
        finally:
            numeral.close()

    def test_it_centres_on_the_region_it_is_given(self):
        # Inside the region, not on the bar: it goes where the user is
        # already looking. The old build put the count on the pill, and the
        # opening seconds of every recording were still of somebody looking
        # away from the frame.
        numeral = CountdownNumeral()
        try:
            region = QRect(400, 300, 600, 400)
            numeral.show_centered_on(region)

            # QRectF's centre, not QRect's: QRect.center() floors to the
            # pixel left of true centre (699 for a 600-wide rect at x=400),
            # and a countdown that sits half a pixel off the region it is
            # announcing is not worth inheriting that convention for.
            centre = QRectF(region).center()
            half = 120 / 2
            assert numeral.x() == round(centre.x() - half)
            assert numeral.y() == round(centre.y() - half)
        finally:
            numeral.close()

    def test_the_numeral_it_paints_is_the_one_it_was_given(self):
        numeral = CountdownNumeral()
        try:
            numeral.set_seconds(3)
            three = numeral.grab().toImage()
            numeral.set_seconds(1)
            one = numeral.grab().toImage()

            assert three != one
        finally:
            numeral.close()


class TestFlowMenu:
    """The dropdowns. A top-level popup rather than a child of the bar,
    because an open menu has to paint above the hint pill *below* the bar
    and an effect-bearing parent traps it in its own stacking context --
    the HTML reference hit exactly this with `backdrop-filter`.
    """

    def _rows(self, disabled_reason=""):
        return [
            ("system", "System", "Desktop output", "", disabled_reason),
            ("mic", "Mic", "Default input", "", disabled_reason),
            ("off", "Muted", "No audio track at all", "", ""),
        ]

    def test_it_is_a_popup_not_a_child(self):
        menu = FlowMenu(self._rows(), "off", 250)
        try:
            assert menu.parent() is None
            assert bool(menu.windowFlags() & Qt.WindowType.Popup)
        finally:
            menu.close()

    def test_choosing_a_row_reports_its_value_and_closes(self):
        menu = FlowMenu(self._rows(), "off", 250)
        try:
            chosen = []
            menu.chosen.connect(chosen.append)

            row_h = menu._row_height()
            y = tokens.FlowMetric.MENU_PAD + row_h + row_h / 2  # the second row
            QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=QPoint(40, int(y)))

            assert chosen == ["mic"]
        finally:
            menu.close()

    def test_a_disabled_row_refuses_to_be_chosen(self):
        # The handoff's rule is that an option which cannot work says why
        # rather than vanishing -- but saying why and then accepting the
        # click would be worse than either.
        menu = FlowMenu(self._rows("Not available on Linux"), "off", 250)
        try:
            chosen = []
            menu.chosen.connect(chosen.append)

            row_h = menu._row_height()
            y = tokens.FlowMetric.MENU_PAD + row_h / 2  # the first, disabled row
            QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=QPoint(40, int(y)))

            assert chosen == []
        finally:
            menu.close()

    def test_a_click_outside_any_row_chooses_nothing(self):
        menu = FlowMenu(self._rows(), "off", 250)
        try:
            chosen = []
            menu.chosen.connect(chosen.append)

            QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=QPoint(40, 1))

            assert chosen == []
        finally:
            menu.close()

    def test_opening_upward_puts_it_clear_of_the_anchor(self):
        # Audio opens upward so it never covers the region being recorded,
        # which is the one thing on screen the user is trying to look at.
        menu = FlowMenu(self._rows(), "off", 250)
        try:
            anchor = QRect(500, 700, 28, 28)
            menu.open_above(anchor)

            assert menu.y() + menu.height() <= anchor.top()
        finally:
            menu.close()

    def test_opening_downward_puts_it_clear_the_other_way(self):
        menu = FlowMenu(self._rows(), "off", 250)
        try:
            anchor = QRect(500, 100, 28, 28)
            menu.open_below(anchor)

            assert menu.y() >= anchor.bottom()
        finally:
            menu.close()


class TestAMenuNeverLeavesTheScreen:
    """Reported with a screenshot: the recording delay menu opened downward
    from a bar low on the screen, so "3s" and "5s" ran off the bottom edge
    and under the taskbar, where they could not be clicked.

    `within` is passed explicitly here rather than left to
    `QGuiApplication.screenAt`: the offscreen platform's screen is not the
    one the assertion is about, and a placement test that depends on the
    runner's monitor answers differently on every machine.
    """

    SCREEN = QRect(0, 0, 1920, 1040)

    def _menu(self):
        rows = [(value, value, "", "", "") for value in ("No delay", "3s", "5s", "10s")]
        menu = FlowMenu(rows, "No delay", 160)
        menu.adjustSize()
        return menu

    def test_it_flips_above_a_control_near_the_bottom(self):
        menu = self._menu()
        # A bar sitting just above the taskbar: there is no room under it.
        anchor = QRect(900, 1000, 90, 32)

        menu.open_below(anchor, self.SCREEN)

        assert menu.geometry().bottom() <= self.SCREEN.bottom()
        assert menu.geometry().bottom() <= anchor.top()

    def test_it_flips_below_a_control_near_the_top(self):
        menu = self._menu()
        # The recording bar's own home: 12px under the top of the screen.
        anchor = QRect(900, 12, 90, 32)

        menu.open_above(anchor, self.SCREEN)

        assert menu.geometry().top() >= self.SCREEN.top()
        assert menu.geometry().top() >= anchor.bottom()

    def test_it_stays_on_screen_at_the_right_edge(self):
        menu = self._menu()
        anchor = QRect(self.SCREEN.right() - 40, 400, 32, 32)

        menu.open_below(anchor, self.SCREEN)

        assert menu.geometry().right() <= self.SCREEN.right()
        assert menu.geometry().left() >= self.SCREEN.left()

    def test_it_stays_on_screen_at_the_left_edge(self):
        menu = self._menu()
        anchor = QRect(self.SCREEN.left() + 4, 400, 32, 32)

        menu.open_below(anchor, self.SCREEN)

        assert menu.geometry().left() >= self.SCREEN.left()

    def test_it_still_opens_where_asked_when_there_is_room(self):
        menu = self._menu()
        anchor = QRect(900, 500, 90, 32)

        menu.open_below(anchor, self.SCREEN)

        assert menu.geometry().top() >= anchor.bottom()
