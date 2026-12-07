"""The chooser's mode menu."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QPainter, QRegion
from PySide6.QtWidgets import QWidget

from snipux.chooser import Chooser
from snipux.chooser.menurow import _MenuRow
from snipux.chooser.modes import RowSpec
from snipux.chooser.painting import chooser_font
from snipux.design import tokens
from snipux.flowbars import reopenguard
from tests.chooser_support import (
    FONT,
    METRIC,
    brightest,
    centre,
    click,
    every_mode_available,
)
# Fixtures: pytest finds them by name in the module that uses them.
from tests.chooser_support import _no_windows_left_behind, qapp  # noqa: F401


class TestTheModeMenu:
    @staticmethod
    def _open(chooser):
        click(chooser.row.mode_chip)
        return chooser._menu

    @staticmethod
    def _tooltips(kind):
        chooser = Chooser(parent=None)
        every_mode_available(chooser)
        chooser.set_kind(kind)
        rows, _last_region = chooser._mode_rows()
        return {spec.value: spec.tooltip for spec in rows}

    def test_one_row_per_mode_then_a_rule_then_last_region(self):
        chooser = Chooser(parent=None)

        menu = self._open(chooser)

        layout = menu.layout()
        widgets = [layout.itemAt(i).widget() for i in range(layout.count())]
        values = [widget.value for widget in widgets if isinstance(widget, _MenuRow)]
        assert values == [m[0] for m in tokens.CAPTURE_MODES] + [tokens.LAST_REGION_MODE]
        assert widgets.index(menu.rule) == len(tokens.CAPTURE_MODES)
        assert menu.width() == METRIC.MENU_W_MODE

    def test_it_is_a_top_level_popup_so_it_paints_over_the_hint_pill(self):
        # Held, or the chooser -- and the menu, a child of its row -- is
        # collected before the assertions run.
        chooser = Chooser(parent=None)
        menu = self._open(chooser)

        assert menu.isWindow()
        assert menu.windowType() == Qt.WindowType.Popup

    def test_each_row_is_glyph_label_and_shortcut_with_no_note(self):
        chooser = Chooser(parent=None)
        every_mode_available(chooser)
        keys = {mode: key for key, mode in tokens.MODE_KEYS.items()}

        rows, _last_region = chooser._mode_rows()

        for spec, (label, glyph, _note) in zip(rows, tokens.CAPTURE_MODES):
            assert (spec.label, spec.glyph, spec.shortcut) == (label, glyph, keys[label])
            assert spec.subtitle == ""

    def test_the_notes_are_the_tooltips_now(self):
        tooltips = self._tooltips("stills")

        assert list(tooltips.values()) == [note for _l, _g, note in tokens.CAPTURE_MODES]

    def test_the_record_side_tooltip_says_a_window_is_filmed_where_it_is(self):
        # The recorder is handed a rectangle once and does not follow the
        # window afterwards, which is the surprise worth naming up front.
        tooltip = self._tooltips("record")["Window"]

        assert tooltip == tokens.RECORD_MODE_NOTE["Window"]
        assert "where it is" in tooltip.lower()

    def test_window_and_full_screen_do_not_describe_the_same_thing(self):
        # "if you're capturing a window, you're capturing a full screen?"
        tooltips = self._tooltips("stills")

        assert "window" in tooltips["Window"].lower()
        assert "monitor" in tooltips["Full screen"].lower()

    def test_window_says_what_it_asks_of_you_on_both_sides(self):
        for kind in ("stills", "record"):
            assert "click" in self._tooltips(kind)["Window"].lower()

    def test_window_and_active_window_cannot_be_confused_at_a_glance(self):
        for kind in ("stills", "record"):
            tooltips = self._tooltips(kind)
            assert tooltips["Window"] != tooltips[tokens.ACTIVE_WINDOW_MODE]
            assert "click" not in tooltips[tokens.ACTIVE_WINDOW_MODE].lower()

    def test_picking_a_row_adopts_the_mode_and_closes_the_menu(self):
        chooser = Chooser(parent=None)
        chosen = []
        chooser.modeChosen.connect(chosen.append)
        menu = self._open(chooser)

        click(menu._rows["Window"])

        assert chooser.mode == "Window"
        assert chosen == ["Window"]
        assert chooser._menu is None
        assert not chooser.row.mode_chip.is_open()

    def test_the_chosen_row_is_ticked(self):
        chooser = Chooser(parent=None)
        menu = self._open(chooser)

        assert menu._rows["Region"].selected
        assert not menu._rows["Window"].selected

    def test_clicking_the_chip_again_closes_it(self):
        chooser = Chooser(parent=None)
        self._open(chooser)

        click(chooser.row.mode_chip)

        assert chooser._menu is None

    def test_a_menu_that_closes_itself_leaves_the_chip_closed(self):
        # A popup closes on a click anywhere else, and on Escape.
        chooser = Chooser(parent=None)
        menu = self._open(chooser)

        menu.close()

        assert chooser._menu is None
        assert not chooser.row.mode_chip.is_open()


class TestAGreyedModeRowCarriesItsReason:
    """A mode that cannot work stays in the menu, greyed, with its reason in
    the subtitle slot Last region uses for its dimensions."""

    @staticmethod
    def _spec(chooser, value):
        rows, last_region = chooser._mode_rows()
        return {spec.value: spec for spec in rows + [last_region]}[value]

    def test_browser_is_greyed_with_its_reason_by_default(self):
        spec = self._spec(Chooser(parent=None), tokens.BROWSER_MODE)

        assert (spec.disabled, spec.subtitle) == (True, tokens.BROWSER_UNAVAILABLE)

    def test_browser_is_greyed_on_the_record_side_even_with_a_browser(self):
        chooser = Chooser(parent=None)
        chooser.set_browser_available(True)
        chooser.set_kind("record")

        spec = self._spec(chooser, tokens.BROWSER_MODE)

        assert (spec.disabled, spec.subtitle) == (
            True, tokens.RECORD_DISABLED_MODES[tokens.BROWSER_MODE]
        )

    def test_active_window_is_greyed_with_its_reason_by_default(self):
        spec = self._spec(Chooser(parent=None), tokens.ACTIVE_WINDOW_MODE)

        assert (spec.disabled, spec.subtitle) == (True, tokens.ACTIVE_WINDOW_UNAVAILABLE)

    def test_active_window_says_when_the_platform_cannot_name_a_window(self):
        chooser = Chooser(parent=None)

        chooser.set_active_window_available(False, tokens.ACTIVE_WINDOW_UNSUPPORTED)

        assert self._spec(chooser, tokens.ACTIVE_WINDOW_MODE).subtitle == (
            tokens.ACTIVE_WINDOW_UNSUPPORTED
        )

    def test_stills_offers_every_mode_once_each_is_possible(self):
        chooser = Chooser(parent=None)
        every_mode_available(chooser)

        rows, last_region = chooser._mode_rows()

        assert not any(spec.disabled for spec in rows + [last_region])

    def test_record_leaves_region_full_screen_and_the_windows_enabled(self):
        chooser = Chooser(parent=None)
        every_mode_available(chooser)
        chooser.set_kind("record")

        for mode in ("Region", "Full screen", "Window", tokens.ACTIVE_WINDOW_MODE):
            assert self._spec(chooser, mode).disabled is False, mode

    def test_a_greyed_row_paints_its_reason_under_its_label(self):
        spec = RowSpec(
            "Browser", "panel", "Browser", "B",
            subtitle=tokens.BROWSER_UNAVAILABLE, disabled=True,
        )
        row, other = _MenuRow(spec), _MenuRow(spec._replace(subtitle="x"))
        for each in (row, other):
            each.resize(METRIC.MENU_W_MODE - 2 * METRIC.MENU_PAD, each.height())
        pad_v, _pad_h = METRIC.MENU_ROW_PAD

        size = row.grab().deviceIndependentSize()

        # Within a physical pixel: 39 logical px is 58.5 physical at 1.5,
        # which the grab rounds to 59 and reports back as 39.33.
        expected = 2 * pad_v + math.ceil(
            FONT.MENU_LABEL[0] + METRIC.MENU_NOTE_GAP + FONT.MENU_NOTE[0]
        )
        assert abs(size.height() - expected) < 1
        assert row.grab().toImage() != other.grab().toImage()

    def test_a_disabled_row_swallows_its_press_but_never_clicks(self):
        # SNX-108's fix still applies to a disabled row -- the press must not
        # reach the frame behind the menu -- but the release must not click.
        row = _MenuRow(RowSpec("Browser", "panel", "Browser", "B", subtitle="nope", disabled=True))
        row.resize(METRIC.MENU_W_MODE, row.height())
        clicked = []
        row.clicked.connect(clicked.append)

        click(row)

        assert clicked == []

    def test_an_enabled_row_still_clicks_for_comparison(self):
        row = _MenuRow(RowSpec("Region", "crop", "Region", "R"))
        row.resize(METRIC.MENU_W_MODE, row.height())
        clicked = []
        row.clicked.connect(clicked.append)

        click(row)

        assert clicked == ["Region"]

    def test_a_disabled_rows_shortcut_is_dimmer_than_an_enabled_ones(self):
        # At full strength a disabled row's letter reads as if the key still
        # did something. Painted on the menu's own dark ground, where dimmer
        # means darker.
        width = METRIC.MENU_W_MODE - 2 * METRIC.MENU_PAD
        _pad_v, pad_h = METRIC.MENU_ROW_PAD
        right = width - pad_h - METRIC.MENU_TICK - METRIC.MENU_ROW_GAP
        left = right - math.ceil(
            QFontMetricsF(chooser_font(FONT.MENU_SHORTCUT, mono=True)).horizontalAdvance("W")
        )

        def ink(disabled):
            row = _MenuRow(RowSpec("Window", "window", "Window", "W", disabled=disabled))
            row.resize(width, row.height())
            image = QImage(row.size(), QImage.Format.Format_ARGB32)
            image.fill(QColor(tokens.BarColor.MENU_BG))
            painter = QPainter(image)
            row.render(painter, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
            painter.end()
            return brightest(image, left, right)

        assert ink(disabled=True) < ink(disabled=False)

    def test_every_reason_fits_its_subtitle_slot(self):
        # The column a row gives its label and subtitle is what is left of
        # the menu's width after the glyph, the tick and that row's own
        # shortcut. Measured, and capped in characters as well: the
        # offscreen face this suite measures is narrower than some a user
        # has -- Segoe UI measured about half as wide again.
        _pad_v, pad_h = METRIC.MENU_ROW_PAD
        shortcut_font = QFontMetricsF(chooser_font(FONT.MENU_SHORTCUT, mono=True))
        reason_font = QFontMetricsF(chooser_font(FONT.MENU_NOTE))
        full = (
            METRIC.MENU_W_MODE - 2 * METRIC.MENU_PAD - 2 * pad_h - METRIC.MENU_ROW_ICON
            - METRIC.MENU_TICK - 3 * METRIC.MENU_ROW_GAP
        )
        keys = {mode: key for key, mode in tokens.MODE_KEYS.items()}
        cases = [
            (tokens.BROWSER_UNAVAILABLE, keys[tokens.BROWSER_MODE]),
            (tokens.ACTIVE_WINDOW_UNAVAILABLE, keys[tokens.ACTIVE_WINDOW_MODE]),
            (tokens.ACTIVE_WINDOW_UNSUPPORTED, keys[tokens.ACTIVE_WINDOW_MODE]),
            (tokens.LAST_REGION_NONE, tokens.LAST_REGION_SHORTCUT),
            (tokens.LAST_REGION_OFF_DESK, tokens.LAST_REGION_SHORTCUT),
        ] + [(reason, keys[mode]) for mode, reason in tokens.RECORD_DISABLED_MODES.items()]

        for reason, shortcut in cases:
            budget = full - math.ceil(shortcut_font.horizontalAdvance(shortcut))
            assert reason_font.horizontalAdvance(reason) <= budget, reason
            # 30 characters fit beside a one-letter shortcut on a real
            # screen; the cap shrinks with the room.
            assert len(reason) <= 30 * budget / (full - shortcut_font.horizontalAdvance("W")), reason


class TestClickingTheChipClosesTheMenu:
    """Reported from a real Windows session: the mode menu could not be
    closed by clicking the chip that opened it -- it flickered and came
    straight back.

    The popup holds the mouse, so the dismissing press never reaches the
    chip while the menu is up. Qt closes the popup first and the chip sees
    the press afterwards, by which time the chooser has already forgotten
    the menu was open -- so the click reads as "open it", not "close it".
    That order is what these tests reproduce: `closed` fires, and only then
    does the chip's click arrive.
    """

    @staticmethod
    def _over_the_chip(monkeypatch, chooser):
        chip = chooser.row.mode_chip
        centre = chip.mapToGlobal(QPoint(chip.width() // 2, chip.height() // 2))
        monkeypatch.setattr(reopenguard.QCursor, "pos", staticmethod(lambda: centre))

    def test_the_dismissing_press_does_not_reopen_it(self, monkeypatch):
        chooser = Chooser(parent=None)
        chooser._toggle_menu()
        assert chooser._menu is not None
        self._over_the_chip(monkeypatch, chooser)

        # What Qt does, in this order: the popup closes itself on the press,
        # then that same press is delivered to the chip underneath.
        chooser._on_menu_closed()
        chooser._toggle_menu()

        assert chooser._menu is None, "the menu reopened instead of staying closed"

    def test_a_later_click_on_the_same_chip_still_opens_it(self, monkeypatch):
        chooser = Chooser(parent=None)
        chooser._toggle_menu()
        self._over_the_chip(monkeypatch, chooser)
        chooser._on_menu_closed()
        # Past the guard's window: a deliberate second click, not the press
        # that closed the menu arriving late.
        monkeypatch.setattr(
            chooser._menu_guard, "_closed_at", time.monotonic() - 5.0, raising=False
        )

        chooser._toggle_menu()

        assert chooser._menu is not None

    def test_a_press_somewhere_else_does_not_block_the_chip(self, monkeypatch):
        chooser = Chooser(parent=None)
        chooser._toggle_menu()
        # Dismissed by a click well away from the chip -- on the frozen
        # frame, say. The next click on the chip is a real one.
        monkeypatch.setattr(
            reopenguard.QCursor, "pos", staticmethod(lambda: QPoint(4000, 4000))
        )
        chooser._on_menu_closed()

        chooser._toggle_menu()

        assert chooser._menu is not None


class TestTheMenuHonoursTheShortcutsItPrints:
    """Every row in the mode menu prints its shortcut down the right-hand
    side. A popup holds the keyboard while it is open, so the overlay's own
    keyPressEvent -- and through it the chooser's handle_key -- never runs,
    and every one of those letters did nothing. Reported with a screenshot
    of R, W, F, A and B sitting there.
    """

    @staticmethod
    def _press(menu, key, text, modifiers=Qt.KeyboardModifier.NoModifier):
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QKeyEvent

        menu.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, modifiers, text))

    def _open(self):
        chooser = Chooser(parent=None)
        every_mode_available(chooser)
        chooser._toggle_menu()
        return chooser, chooser._menu

    def test_a_rows_letter_picks_it(self):
        chooser, menu = self._open()
        picked = []
        menu.picked.connect(picked.append)

        self._press(menu, Qt.Key.Key_W, "w")

        assert picked == ["Window"]

    def test_every_letter_the_menu_prints_works(self):
        chooser, menu = self._open()
        picked = []
        menu.picked.connect(picked.append)

        for key, text in (
            (Qt.Key.Key_R, "r"), (Qt.Key.Key_W, "w"),
            (Qt.Key.Key_F, "f"), (Qt.Key.Key_A, "a"),
        ):
            self._press(menu, key, text)

        assert picked == ["Region", "Window", "Full screen", "Active window"]

    def test_a_greyed_row_ignores_its_key_as_it_ignores_its_click(self):
        chooser = Chooser(parent=None)
        chooser.set_browser_available(False)     # Browser has nothing to capture
        chooser._toggle_menu()
        picked = []
        chooser._menu.picked.connect(picked.append)

        self._press(chooser._menu, Qt.Key.Key_B, "b")

        assert picked == []

    def test_a_key_the_menu_does_not_print_is_left_alone(self):
        chooser, menu = self._open()
        picked = []
        menu.picked.connect(picked.append)

        self._press(menu, Qt.Key.Key_Z, "z")

        assert picked == []
