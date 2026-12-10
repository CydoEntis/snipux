"""A scrolling screenshot in the app: its bar, its ending, where it goes."""

import pytest
from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QImage, qRgb
from PySide6.QtTest import QTest

from app_support import (
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    make_controller,
    make_transport_state,
    qapp,
)
from scrolling_support import Window, differing_rows, text_page
from snipux import output, platform, setup_desktop
from snipux.app.scrolling import flow, hiding, messages
from snipux.capture import BackendRegistry
from snipux.flowbars import ScrollingBar
from snipux.overlay.sensitivecheck import HIDE_PADDING
from snipux.scrolling import Progress, ScrollRequest
from snipux.sensitive import RecognitionFailed, RecognizedWord
from snipux.shapes import Watermark
from test_scrolling_watching import REGION, Screen, until

DESK = [QRectF(0, 0, 1280, 800)]


@pytest.fixture(scope="module")
def page():
    return text_page(300, 1400)


@pytest.fixture(autouse=True)
def _scrolls_here(monkeypatch):
    monkeypatch.setattr(platform.current, "follows_scrolling", lambda: True)
    monkeypatch.setattr(platform.current, "scrolling_unavailable_reason", lambda: "")
    monkeypatch.setattr(flow, "_OVERLAY_GONE_MS", 0)


@pytest.fixture
def app(make_controller, monkeypatch):
    def make(backend, geometries=DESK):
        controller = make_controller(
            BackendRegistry([backend]),
            FakeTransport(make_transport_state()),
            monitor_geometries=geometries,
        )
        controller.said = []
        monkeypatch.setattr(
            controller.notices,
            "notify",
            lambda message, **kw: controller.said.append(message),
        )
        controller.copied = []
        monkeypatch.setattr(output, "copy_image_to_clipboard", controller.copied.append)
        return controller

    return make


def request(outcome="instant", region=REGION, **more):
    return ScrollRequest(QRectF(region), outcome, **more)


def scrolled(controller, backend, asked=None, grabs=6):
    """Ask, and let it be scrolled."""
    assert controller.scrolling.request(asked or request()) is None
    until(lambda: backend.grabs >= grabs)


class TestTheBar:
    def test_it_stays_out_of_the_region(self, app, page):
        controller = app(Screen(page, [0]))
        region = QRectF(200, 100, 300, 240)
        assert controller.scrolling.request(request(region=region)) is None
        chrome = controller.scrolling.chrome
        assert not QRectF(chrome.bar.geometry()).intersects(region)
        for strip in chrome.outline.widgets():
            assert not QRectF(strip.geometry()).intersects(region)

    def test_with_no_room_for_it_the_reason_is_given(self, app, page, monkeypatch):
        monkeypatch.setattr(platform.current, "exclude_from_capture", lambda w: False)
        controller = app(Screen(page, [0]))
        whole = request(region=DESK[0])
        assert controller.scrolling.request(whole) == messages.NO_ROOM
        assert not controller.scrolling.is_running
        assert controller.scrolling.chrome.bar is None

    def test_it_stands_over_the_region_where_grabs_leave_it_out(
        self, app, page, monkeypatch
    ):
        monkeypatch.setattr(platform.current, "exclude_from_capture", lambda w: True)
        controller = app(Screen(page, [0]))
        assert controller.scrolling.request(request(region=DESK[0])) is None
        assert DESK[0].contains(QRectF(controller.scrolling.chrome.bar.geometry()))

    def test_where_the_compositor_must_place_it_and_does_not(
        self, app, page, monkeypatch
    ):
        monkeypatch.setattr(platform.current, "places_windows", lambda: False)
        monkeypatch.setattr(
            platform.current, "place_recording_controls", lambda *a: False
        )
        controller = app(Screen(page, [0]))
        assert controller.scrolling.request(request()) == messages.NO_ROOM

    def test_an_outline_that_cannot_be_shown_is_done_without(
        self, app, page, monkeypatch
    ):
        monkeypatch.setattr(
            platform.current, "show_recording_frame", lambda widgets: False
        )
        controller = app(Screen(page, [0]))
        assert controller.scrolling.request(request()) is None
        assert controller.scrolling.chrome.outline.widgets() == []

    def test_it_is_as_wide_whatever_it_says(self):
        bar = ScrollingBar(messages.ALL)
        width = bar.sizeHint().width()
        for message in messages.ALL:
            bar.say(message, warning=True)
            assert bar.sizeHint().width() == width
            assert bar._message.width() >= bar._message.sizeHint().width()
        bar.close()

    def test_enter_and_esc_where_it_has_focus(self):
        bar, pressed = ScrollingBar(messages.ALL), []
        bar.doneClicked.connect(lambda: pressed.append("done"))
        bar.cancelClicked.connect(lambda: pressed.append("cancel"))
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Escape):
            QTest.keyClick(bar, key)
        assert pressed == ["done", "done", "cancel"]
        bar.close()

    def test_it_does_not_take_focus_from_what_is_scrolled(self):
        bar = ScrollingBar(messages.ALL)
        assert bar.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        bar.close()


class TestWhatItSays:
    def said(self, controller):
        return controller.scrolling.chrome.bar.message()

    def test_how_far_it_has_got(self, app, page):
        screen = Screen(page, [0, 100, 200, 300, 400, 480])
        controller = app(screen)
        scrolled(controller, screen)
        until(lambda: self.said(controller) == "Scroll down · 3 screens")

    def test_one_frame_lost_is_not_worth_a_word(self, app, page):
        screen = Screen(page, [0, 900, 80])
        controller = app(screen)
        shown = []
        controller.scrolling.chrome.say = lambda message, **kw: shown.append(message)
        scrolled(controller, screen)
        assert messages.TOO_FAST not in shown

    def test_too_fast_and_then_back(self, app, page):
        screen = Screen(page, [0, *[900] * 6, 100])
        controller = app(screen)
        scrolled(controller, screen, grabs=5)
        until(lambda: self.said(controller) == messages.TOO_FAST)
        until(lambda: self.said(controller).startswith(messages.START))

    def test_every_problem_has_its_words(self):
        assert set(messages.PROBLEMS) == {Progress.LOST, Progress.UNSURE}
        assert all(each in messages.ALL for each in messages.PROBLEMS.values())

    def test_the_limit_is_said_and_stays_said(self, app, page):
        controller = app(Screen(page, [0]))
        controller.scrolling.request(request())
        controller.scrolling._on_progress(Progress.FULL, 30.0)
        assert self.said(controller) == messages.FULL


class TestEnding:
    def test_done_gives_the_picture_and_takes_the_bar_down(self, app, page):
        screen = Screen(page, [0, 80, 160])
        controller = app(screen)
        scrolled(controller, screen)
        controller.scrolling.chrome.doneClicked.emit()
        assert controller.scrolling.chrome.bar is None
        assert controller.scrolling.chrome.outline.widgets() == []
        until(lambda: controller.copied)
        truth = Window(page, 240).truth(0, 160)
        assert differing_rows(controller.copied[0], truth) == []
        assert controller.said == ["Copied to clipboard"]

    def test_the_snip_shortcut_is_done(self, app, page):
        screen = Screen(page, [0, 80])
        controller = app(screen)
        scrolled(controller, screen)
        controller.start_capture()
        assert controller.overlay.window is None
        until(lambda: controller.copied)

    def test_the_record_shortcut_is_done_too(self, app, page):
        screen = Screen(page, [0, 80])
        controller = app(screen)
        scrolled(controller, screen)
        controller.start_recording_capture()
        assert controller.overlay.window is None
        until(lambda: controller.copied)

    def test_and_the_next_press_of_it_is_a_snip_again(self, app, page):
        screen = Screen(page, [0])
        controller = app(screen)
        scrolled(controller, screen, grabs=1)
        controller.start_capture()
        controller.start_capture()
        assert controller.overlay.window is not None
        until(lambda: controller.copied)

    def test_cancel_drops_it(self, app, page):
        screen = Screen(page, [0, 80])
        controller = app(screen)
        scrolled(controller, screen)
        controller.scrolling.chrome.cancelClicked.emit()
        QTest.qWait(100)
        assert not controller.scrolling.is_running
        assert (controller.copied, controller.said) == ([], [])

    def test_one_at_a_time(self, app, page):
        controller = app(Screen(page, [0]))
        controller.scrolling.request(request())
        assert controller.scrolling.request(request()) == messages.ALREADY

    def test_grabs_that_stop_working_keep_what_there_is(self, app, page):
        screen = Screen(page, [0, 80])
        controller = app(screen)
        scrolled(controller, screen)
        screen.fails = 99
        until(lambda: controller.copied)
        assert controller.copied[0].height() == 240 + 80
        assert messages.CUT_SHORT in controller.said

    def test_done_before_anything_was_grabbed_says_so(self, app, page, monkeypatch):
        monkeypatch.setattr(flow, "_OVERLAY_GONE_MS", 60_000)
        controller = app(Screen(page, [0]))
        controller.scrolling.request(request())
        controller.scrolling.done()
        until(lambda: controller.said)
        assert controller.said == [messages.NOTHING] and controller.copied == []

    def test_no_quiet_backend_is_refused_before_anything_is_shown(self, app, page):
        controller = app(Screen(page, [0], unnoticed=False))
        assert controller.scrolling.request(request()) == messages.CANNOT
        assert controller.scrolling.chrome.bar is None

    def test_quitting_keeps_the_picture_in_the_editor(self, app, page):
        screen = Screen(page, [0, 80])
        controller = app(screen)
        scrolled(controller, screen, request(hide_sensitive=True))
        controller.scrolling.open_before_quitting()
        (opened,) = controller.editors.window.pages
        assert opened.has_unsaved_work
        assert controller.copied == []

    def test_an_update_waits_for_it(self, app, page):
        controller = app(Screen(page, [0]))
        assert controller._busy_with_a_recording() is None
        controller.scrolling.request(request())
        assert "scrolling" in controller._busy_with_a_recording()


class TestFromTheOverlay:
    def test_from_framing_to_the_clipboard(self, app, page):
        screen = Screen(page, [0, 0, 80, 160])
        controller = app(screen)
        controller.start_capture()
        window = controller.overlay.window
        window.chooser.set_after("instant")
        window.choosing.on_mode("Scroll")
        window.commit_selection(QRect(0, 0, 300, 240))
        assert controller.overlay.window is None
        assert controller.scrolling.is_running
        until(lambda: screen.grabs >= 6)
        controller.start_capture()
        until(lambda: controller.copied)
        assert controller.copied[0].height() == 240 + 160

    def test_the_overlay_still_grabs_once(self, app, page):
        screen = Screen(page, [0])
        controller = app(screen)
        controller.start_capture()
        controller.overlay.window.choosing.on_mode("Scroll")
        assert screen.grabs == 1


def picture(rows=400):
    image = QImage(300, rows, QImage.Format.Format_RGB32)
    image.fill(qRgb(255, 255, 255))
    return image


class TestWhereItGoes:
    @pytest.fixture
    def controller(self, app, page):
        return app(Screen(page, [0]))

    def deliver(self, controller, outcome, image=None, **more):
        controller.scrolling.delivery.deliver(image or picture(), request(outcome, **more))

    def test_save(self, controller, tmp_path):
        self.deliver(controller, "save")
        until(lambda: controller.said)
        (saved,) = tmp_path.glob("*.png")
        assert QImage(str(saved)).size() == picture().size()
        assert controller.said == [f"Saved to {tmp_path.name}/{saved.name}"]
        assert controller.copied == []

    def test_instant_where_instant_saves(self, controller, tmp_path, monkeypatch):
        monkeypatch.setattr(setup_desktop, "load_instant_saves", lambda cd=None: True)
        self.deliver(controller, "instant")
        until(lambda: controller.said)
        assert list(tmp_path.glob("*.png")) and controller.copied == []

    @pytest.mark.parametrize("outcome", ["save", "instant"])
    def test_both_saves_copies_and_says_so_once(
        self, controller, tmp_path, monkeypatch, outcome
    ):
        monkeypatch.setattr(setup_desktop, "load_instant_saves", lambda cd=None: True)
        monkeypatch.setattr(setup_desktop, "load_copy_on_save", lambda cd=None: True)
        monkeypatch.setattr(
            output, "copy_image_to_clipboard",
            lambda image, **kw: controller.copied.append(image),
        )
        self.deliver(controller, outcome)
        until(lambda: controller.said)
        (saved,) = tmp_path.glob("*.png")
        assert controller.said == [f"Copied and saved to {tmp_path.name}/{saved.name}"]
        assert len(controller.copied) == 1

    def test_with_confirmations_off_nothing_is_said(self, controller, tmp_path, monkeypatch):
        monkeypatch.setattr(setup_desktop, "load_confirmations", lambda cd=None: False)
        monkeypatch.setattr(setup_desktop, "load_instant_saves", lambda cd=None: False)
        self.deliver(controller, "instant")
        until(lambda: controller.copied)
        assert controller.said == []

    def test_review_saves_and_opens_it(self, controller, tmp_path):
        self.deliver(controller, "review")
        until(lambda: controller.editors.window is not None)
        (opened,) = controller.editors.window.pages
        assert opened.document_path in list(tmp_path.glob("*.png"))

    def test_edit_opens_it_unsaved(self, controller, tmp_path):
        self.deliver(controller, "edit")
        (opened,) = controller.editors.window.pages
        assert opened.document_path is None and opened.has_unsaved_work
        assert list(tmp_path.glob("*.png")) == []

    @pytest.mark.parametrize("how", ["folder", "write"])
    def test_a_save_that_fails_is_copied_and_opened(self, controller, monkeypatch, how):
        def fail(image, directory, *, on_written, pattern=None):
            if how == "folder":
                raise OSError("disk full")
            on_written(None, OSError("disk full"))

        monkeypatch.setattr(output, "save_image_later", fail)
        self.deliver(controller, "save")
        assert len(controller.copied) == 1
        assert "disk full" in controller.said[0]
        assert controller.editors.window.pages[0].has_unsaved_work

    def test_it_is_among_the_recent_ones(self, controller, tmp_path):
        self.deliver(controller, "save")
        until(lambda: controller.said)
        assert [str(each) for each in controller.saves.existing()] == [
            str(each) for each in tmp_path.glob("*.png")
        ]

    def test_the_watermark_is_stamped(self, controller):
        mark = Watermark(corner="br", opacity=100, text="MINE")
        self.deliver(controller, "instant", watermark=mark)
        stamped = controller.copied[0]
        assert stamped.size() == picture().size()
        assert differing_rows(stamped, picture()) != []

    def test_without_boxes_or_mark_not_a_pixel_is_touched(self, controller):
        original = picture()
        self.deliver(controller, "instant", image=original)
        assert differing_rows(controller.copied[0], original) == []


def words(text, rect):
    return [[RecognizedWord(text, QRectF(*rect))]]


class TestHideSensitive:
    EMAIL = "someone@example.com"

    @pytest.fixture
    def controller(self, app, page):
        return app(Screen(page, [0]))

    def recognise(self, monkeypatch, answer):
        monkeypatch.setattr(platform.current, "recognize_text", answer)

    def deliver(self, controller, image, region=REGION, outcome="instant"):
        controller.scrolling.delivery.deliver(
            image, request(outcome, region=region, hide_sensitive=True)
        )

    def test_what_is_found_is_covered_before_it_leaves(self, controller, monkeypatch):
        self.recognise(monkeypatch, lambda image: words(self.EMAIL, (50, 100, 120, 14)))
        self.deliver(controller, picture())
        assert controller.copied == []
        until(lambda: controller.copied)
        image = controller.copied[0]
        assert image.pixelColor(100, 106).lightness() == 0
        assert image.pixelColor(100, 90).lightness() == 255

    def test_on_a_scaled_screen_the_box_is_over_its_word(self, controller, monkeypatch):
        # 300 physical pixels for 150 logical ones.
        self.recognise(monkeypatch, lambda image: words(self.EMAIL, (50, 100, 120, 14)))
        self.deliver(controller, picture(), region=QRectF(0, 0, 150, 120))
        until(lambda: controller.copied)
        image = controller.copied[0]
        assert image.size() == QSize(300, 400)
        assert image.pixelColor(52, 102).lightness() == 0
        assert image.pixelColor(168, 112).lightness() == 0
        assert image.pixelColor(100, 100 - round(HIDE_PADDING * 2) - 4).lightness() == 255

    def test_every_stretch_is_read_and_boxed_in_its_own_place(
        self, controller, monkeypatch
    ):
        seen = []

        def recognise(image):
            seen.append(image.height())
            return words(self.EMAIL, (50, 700, 120, 14))

        self.recognise(monkeypatch, recognise)
        self.deliver(controller, picture(3000))
        until(lambda: controller.copied)
        image = controller.copied[0]
        tops = [top for top, _ in hiding.stretches(3000)]
        assert len(seen) == len(tops) > 1
        for top in tops:
            assert image.pixelColor(100, top + 706).lightness() == 0

    def test_the_stretches_cover_everything_and_overlap(self):
        for rows in (1, 1600, 1601, 4000, 30_000):
            parts = hiding.stretches(rows)
            assert parts[0][0] == 0 and sum(parts[-1]) == rows
            for (top, size), (next_top, _) in zip(parts, parts[1:]):
                assert top < next_top < top + size

    @pytest.mark.parametrize("error", [RecognitionFailed("no engine"), ValueError("x")])
    def test_one_that_could_not_be_read_leaves_nowhere(
        self, controller, monkeypatch, tmp_path, error
    ):
        def recognise(image):
            raise error

        self.recognise(monkeypatch, recognise)
        self.deliver(controller, picture())
        until(lambda: controller.editors.window is not None)
        (opened,) = controller.editors.window.pages
        assert opened.has_unsaved_work
        assert controller.copied == [] and list(tmp_path.glob("*.png")) == []
        assert "was not hidden" in controller.said[-1]
