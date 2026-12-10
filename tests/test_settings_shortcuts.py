"""Settings' Shortcuts page: capturing a combination, and the clash check."""

from __future__ import annotations

import json

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from snipux import handoff, platform, setup_desktop
from snipux.platform.linux.hyprland import binds, ctl
from snipux.platform.windows import HotkeyEventFilter
from snipux.settings.pages.shortcuts import ShortcutsPage, clashes, keys
from snipux.settings.writer import Writer

# Whatever OS runs this, so it is the GNOME check these tests meet.
pytestmark = pytest.mark.usefixtures("gnome_conflict_check")

_CTRL = Qt.KeyboardModifier.ControlModifier
_ALT = Qt.KeyboardModifier.AltModifier
_SHIFT = Qt.KeyboardModifier.ShiftModifier
_SUPER = Qt.KeyboardModifier.MetaModifier
_NONE = Qt.KeyboardModifier.NoModifier


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def gnome_holds(monkeypatch):
    """GNOME's bindings, empty until a test puts one in."""
    taken: dict[str, str] = {}
    monkeypatch.setattr(
        setup_desktop,
        "find_shortcut_conflicts_named",
        lambda keys: [("key", taken[keys])] if keys in taken else [],
    )
    return taken


@pytest.fixture
def saved():
    return []


@pytest.fixture
def make_page(tmp_path, saved):
    def build() -> ShortcutsPage:
        writer = Writer(tmp_path)
        writer.saved.connect(saved.append)
        return ShortcutsPage(writer)

    return build


def _press(box, key, modifiers=_NONE):
    QApplication.sendEvent(box, QKeyEvent(QEvent.Type.KeyPress, key, modifiers))


def _release(box, key, modifiers=_NONE):
    QApplication.sendEvent(box, QKeyEvent(QEvent.Type.KeyRelease, key, modifiers))


def _capture(row, key, modifiers=_NONE):
    row.change.click()
    _press(row.box, key, modifiers)


def _stored(tmp_path) -> dict:
    path = setup_desktop.config_path(tmp_path)
    return json.loads(path.read_text()) if path.exists() else {}


def _says(page, action) -> str:
    return page.rows[action].status.status.text


def _keys(page, action) -> str:
    return page.rows[action].keys.accessibleName()


class TestWhatItShows:
    def test_every_shortcut_has_a_row(self, make_page):
        assert set(make_page().rows) == set(setup_desktop.ACTIONS)

    def test_it_opens_on_the_defaults_and_writes_nothing(self, make_page, tmp_path):
        page = make_page()

        assert _keys(page, setup_desktop.SNIP) == "Control+Alt+S"
        assert _keys(page, setup_desktop.RECORD) == "Control+Alt+R"
        assert _says(page, setup_desktop.SNIP) == "No clash with GNOME"
        assert _says(page, setup_desktop.MEASURE) == "Tray only"
        assert _stored(tmp_path) == {}

    def test_it_opens_on_what_is_stored(self, make_page, tmp_path):
        setup_desktop.save_record_shortcut("Super+Shift+V", tmp_path)
        setup_desktop.save_history_shortcut(None, tmp_path)

        page = make_page()

        assert _keys(page, setup_desktop.RECORD) == "Super+Shift+V"
        assert _says(page, setup_desktop.HISTORY) == "Not set"
        assert page.rows[setup_desktop.HISTORY].change.text() == "Set"

    def test_the_snip_shortcut_cannot_be_cleared(self, make_page):
        page = make_page()

        assert page.rows[setup_desktop.SNIP].clear.isHidden()
        assert not page.rows[setup_desktop.RECORD].clear.isHidden()

    def test_it_paints_while_listening(self, make_page):
        page = make_page()
        page.rows[setup_desktop.SNIP].change.click()
        page.resize(700, 900)

        assert not page.grab().isNull()


class TestCapturing:
    @pytest.mark.parametrize(
        "action, key",
        [
            (setup_desktop.SNIP, "shortcut"),
            (setup_desktop.RECORD, "record_shortcut"),
            (setup_desktop.HISTORY, "history_shortcut"),
            (setup_desktop.TEXT, "text_shortcut"),
            (setup_desktop.MEASURE, "measure_shortcut"),
            (setup_desktop.STEPS, "steps_shortcut"),
            (setup_desktop.DRAW, "draw_shortcut"),
        ],
    )
    def test_a_combination_is_saved_at_once_and_alone(
        self, make_page, tmp_path, saved, action, key
    ):
        page = make_page()

        _capture(page.rows[action], Qt.Key.Key_K, _CTRL | _SHIFT)

        assert _stored(tmp_path) == {key: "Control+Shift+K"}
        assert saved == [key]
        assert not page.rows[action].listening
        assert _keys(page, action) == "Control+Shift+K"

    def test_modifiers_alone_show_how_far_it_has_got(self, make_page):
        row = make_page().rows[setup_desktop.SNIP]
        row.change.click()

        _press(row.box, Qt.Key.Key_Control)
        _press(row.box, Qt.Key.Key_Alt, _CTRL)

        assert row.box.prompt == "Ctrl + Alt + …"
        assert row.listening

        _release(row.box, Qt.Key.Key_Alt, _CTRL | _ALT)
        assert row.box.prompt == "Ctrl + …"

    def test_a_key_with_no_modifier_asks_for_one(self, make_page, tmp_path):
        row = make_page().rows[setup_desktop.SNIP]

        _capture(row, Qt.Key.Key_K)

        assert row.box.prompt == "Hold Ctrl, Alt, Shift or Super too"
        assert row.listening
        assert _stored(tmp_path) == {}

    @pytest.mark.parametrize(
        "key,held,stored",
        [
            (Qt.Key.Key_Print, _NONE, "Print"),
            (Qt.Key.Key_Print, _SHIFT, "Shift+Print"),
            # What X11 calls the same key while Alt is down.
            (Qt.Key.Key_SysReq, _ALT, "Alt+Print"),
        ],
    )
    def test_print_screen_is_taken_alone_or_with_modifiers(
        self, make_page, tmp_path, key, held, stored
    ):
        row = make_page().rows[setup_desktop.SNIP]

        _capture(row, key, held)

        assert _stored(tmp_path)["shortcut"] == stored
        assert not row.listening

    def test_print_screen_is_taken_from_a_release_with_no_press(self, make_page, tmp_path):
        # All Windows sends for it.
        row = make_page().rows[setup_desktop.SNIP]
        row.change.click()

        _release(row.box, Qt.Key.Key_Print)

        assert _stored(tmp_path)["shortcut"] == "Print"

    def test_a_print_screen_something_else_holds_says_so(self, make_page, gnome_holds):
        gnome_holds["Print"] = "GNOME's screenshot"
        page = make_page()

        _capture(page.rows[setup_desktop.SNIP], Qt.Key.Key_Print)

        assert _says(page, setup_desktop.SNIP) == "Clashes with GNOME: GNOME's screenshot"

    def test_a_key_that_cannot_be_stored_is_said_to_be_one(self, make_page, tmp_path):
        row = make_page().rows[setup_desktop.SNIP]

        _capture(row, Qt.Key.Key_Minus, _CTRL)

        assert row.box.prompt == "That key can't be used"
        assert _stored(tmp_path) == {}

    def test_delete_is_spelled_in_full(self, make_page, tmp_path):
        _capture(make_page().rows[setup_desktop.SNIP], Qt.Key.Key_Delete, _CTRL)

        assert setup_desktop.load_shortcut(tmp_path) == "Control+Delete"

    def test_escape_changes_nothing(self, make_page, tmp_path):
        row = make_page().rows[setup_desktop.RECORD]

        _capture(row, Qt.Key.Key_Escape)

        assert not row.listening
        assert _stored(tmp_path) == {}

    def test_cancel_changes_nothing(self, make_page, tmp_path):
        row = make_page().rows[setup_desktop.RECORD]
        row.change.click()

        row.cancel.click()

        assert not row.listening
        assert _stored(tmp_path) == {}

    def test_losing_focus_cancels(self, make_page):
        row = make_page().rows[setup_desktop.RECORD]
        row.change.click()

        QApplication.sendEvent(row.box, QEvent(QEvent.Type.FocusOut))

        assert not row.listening

    def test_only_one_row_listens(self, make_page):
        page = make_page()
        page.rows[setup_desktop.SNIP].change.click()

        page.rows[setup_desktop.RECORD].change.click()

        assert [row.name for row in page.rows.values() if row.listening] == ["Record"]

    @pytest.mark.parametrize("key", [Qt.Key.Key_Backspace, Qt.Key.Key_Delete])
    def test_backspace_or_delete_alone_clears(self, make_page, tmp_path, key):
        page = make_page()

        _capture(page.rows[setup_desktop.RECORD], key)

        assert setup_desktop.load_record_shortcut(tmp_path) is None
        assert _says(page, setup_desktop.RECORD) == "Not set"

    def test_backspace_does_not_clear_the_snip_shortcut(self, make_page, tmp_path):
        row = make_page().rows[setup_desktop.SNIP]

        _capture(row, Qt.Key.Key_Backspace)

        assert row.listening
        assert _stored(tmp_path) == {}

    def test_the_clear_button_clears(self, make_page, tmp_path, saved):
        page = make_page()

        page.rows[setup_desktop.RECORD].clear.click()

        assert setup_desktop.load_record_shortcut(tmp_path) is None
        assert saved == ["record_shortcut"]
        assert page.rows[setup_desktop.RECORD].clear.isHidden()


class TestSpelling:
    """A key press, as the one string the clash check and the desktop's own
    bindings are keyed on."""

    def test_modifiers_are_in_a_fixed_order(self):
        held = keys.modifiers_held(_SUPER | _SHIFT | _CTRL)

        assert keys.accelerator(Qt.Key.Key_S, held) == "Control+Shift+Super+S"

    def test_named_keys_keep_their_capitals(self):
        assert keys.accelerator(Qt.Key.Key_Print, ["Alt"]) == "Alt+Print"

    def test_a_key_with_no_modifier_is_not_a_shortcut(self):
        # It would swallow that key desktop-wide.
        assert keys.accelerator(Qt.Key.Key_S, []) is None

    def test_what_it_gives_the_command_line_accepts(self):
        spelled = keys.accelerator(Qt.Key.Key_K, ["Control", "Super"])

        assert setup_desktop.validate_shortcut(spelled) is None


class TestOneKeyTwoJobs:
    def test_it_is_refused_before_anything_is_written(self, make_page, tmp_path, saved):
        page = make_page()

        _capture(page.rows[setup_desktop.RECORD], Qt.Key.Key_S, _CTRL | _ALT)

        assert _stored(tmp_path) == {}
        assert saved == []
        assert _keys(page, setup_desktop.RECORD) == "Control+Alt+R"
        assert _says(page, setup_desktop.RECORD) == "Not changed: Ctrl+Alt+S is the same as Snip"

    def test_another_spelling_of_the_same_keys_is_still_the_same(
        self, make_page, tmp_path
    ):
        setup_desktop.save_measure_shortcut("Alt+Control+K", tmp_path)
        page = make_page()

        _capture(page.rows[setup_desktop.SNIP], Qt.Key.Key_K, _CTRL | _ALT)

        assert setup_desktop.load_shortcut(tmp_path) == "Control+Alt+S"

    def test_a_stored_pair_is_pointed_out_on_both(self, make_page, tmp_path):
        setup_desktop.save_measure_shortcut("Control+Alt+S", tmp_path)

        page = make_page()

        assert _says(page, setup_desktop.SNIP) == "Same keys as Measure"
        assert _says(page, setup_desktop.MEASURE) == "Same keys as Snip"

    def test_a_default_freed_by_a_change_shows_up(self, make_page, tmp_path):
        setup_desktop.save_shortcut("Control+Alt+R", tmp_path)
        page = make_page()
        assert _says(page, setup_desktop.RECORD) == "Not set"

        _capture(page.rows[setup_desktop.SNIP], Qt.Key.Key_K, _CTRL | _ALT)

        assert _keys(page, setup_desktop.RECORD) == "Control+Alt+R"


class TestGnome:
    def test_the_footnote_says_nothing_of_altgr(self):
        assert "AltGr" not in clashes.footnote()

    def test_a_taken_key_is_warned_about_and_still_saved(self, make_page, tmp_path, gnome_holds):
        gnome_holds["Control+Alt+T"] = "GNOME's “Launch terminal”"
        page = make_page()

        _capture(page.rows[setup_desktop.SNIP], Qt.Key.Key_T, _CTRL | _ALT)

        assert setup_desktop.load_shortcut(tmp_path) == "Control+Alt+T"
        assert _says(page, setup_desktop.SNIP) == "Clashes with GNOME: GNOME's “Launch terminal”"


class TestHyprland:
    @pytest.fixture(autouse=True)
    def on_hyprland(self, gnome_conflict_check, monkeypatch):
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)
        monkeypatch.setattr(setup_desktop, "find_hyprland_conflict", lambda keys: None)
        self.live = [("Super+Q", "Close window"), ("Control+Alt+RETURN", "Terminal")]
        monkeypatch.setattr(
            platform.current, "live_shortcuts", lambda: self.live, raising=False
        )

    def test_a_free_key_is_said_to_be_one(self, make_page):
        assert _says(make_page(), setup_desktop.SNIP) == "No clash with Hyprland"

    def test_a_live_bind_is_named(self, make_page, tmp_path):
        setup_desktop.save_shortcut("Super+Q", tmp_path)

        assert _says(make_page(), setup_desktop.SNIP) == "Clashes with Hyprland: Close window"

    def test_a_key_is_matched_whatever_its_case(self, make_page, tmp_path):
        setup_desktop.save_shortcut("Control+Alt+Return", tmp_path)

        assert _says(make_page(), setup_desktop.SNIP) == "Clashes with Hyprland: Terminal"

    def test_the_config_is_read_when_the_compositor_cannot_be_asked(
        self, make_page, monkeypatch
    ):
        self.live = None
        monkeypatch.setattr(
            setup_desktop, "find_hyprland_conflict", lambda keys: "one of Omarchy's own bindings"
        )

        assert _says(make_page(), setup_desktop.SNIP) == (
            "Clashes with Hyprland: one of Omarchy's own bindings"
        )

    def test_the_footnote_names_hyprland(self, make_page):
        assert make_page().footnote.text().startswith("Hyprland won't stop")


class TestWindows:
    @pytest.fixture(autouse=True)
    def on_windows(self, gnome_conflict_check, monkeypatch):
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: True))
        self.taken = {}
        monkeypatch.setattr(
            platform.current, "find_shortcut_conflict", self.taken.get, raising=False
        )

    def test_a_taken_key_is_refused(self, make_page, tmp_path, saved):
        self.taken["Control+Alt+K"] = "another application"
        page = make_page()

        _capture(page.rows[setup_desktop.SNIP], Qt.Key.Key_K, _CTRL | _ALT)

        assert _stored(tmp_path) == {}
        assert saved == []
        assert _says(page, setup_desktop.SNIP) == (
            "Not changed: Ctrl+Alt+K is used by another application"
        )

    def test_a_free_key_is_saved(self, make_page, tmp_path):
        _capture(make_page().rows[setup_desktop.SNIP], Qt.Key.Key_K, _CTRL | _ALT)

        assert setup_desktop.load_shortcut(tmp_path) == "Control+Alt+K"

    def test_pressing_the_saved_key_again_is_not_refused(self, make_page):
        # Snipux may have failed to register it at startup, and the probe
        # then finds it taken.
        self.taken["Control+Alt+S"] = "another application"
        page = make_page()

        _capture(page.rows[setup_desktop.SNIP], Qt.Key.Key_S, _CTRL | _ALT)

        assert _says(page, setup_desktop.SNIP) == "Used by another application"

    def test_the_footnote_warns_about_altgr(self):
        assert "AltGr" in clashes.footnote()


def _bind(modmask, key, description="", **more):
    return {"modmask": modmask, "key": key, "description": description, **more}


class TestReadingHyprlandsBinds:
    @staticmethod
    def _live(monkeypatch, *listed):
        monkeypatch.setattr(ctl, "query", lambda what: list(listed))
        return binds.live()

    def test_modifiers_are_spelled_as_snipux_does(self, monkeypatch):
        assert self._live(monkeypatch, _bind(64 | 4 | 1 | 8, "S", "All four")) == [
            ("Control+Alt+Shift+Super+S", "All four")
        ]

    def test_a_bind_by_keycode_is_given_its_key(self, monkeypatch):
        assert self._live(monkeypatch, _bind(64, "", "Workspace 1", keycode=10)) == [
            ("Super+1", "Workspace 1")
        ]

    def test_snipuxs_own_are_left_out(self, monkeypatch):
        ours_lua = _bind(12, "S", setup_desktop.SNIP.hypr_label)
        ours_conf = _bind(12, "R", dispatcher="exec", arg=f"nc -U /tmp/{handoff.SERVER_NAME}")

        assert self._live(monkeypatch, ours_lua, ours_conf) == []

    def test_mouse_and_submap_binds_are_left_out(self, monkeypatch):
        listed = (_bind(64, "mouse:272", mouse=True), _bind(0, "H", submap="resize"))

        assert self._live(monkeypatch, *listed) == []

    def test_one_with_no_description_says_what_it_runs(self, monkeypatch):
        listed = (
            _bind(64, "E", dispatcher="exec", arg="nautilus"),
            _bind(64, "F", dispatcher="HL.Dispatcher(exec_cmd)", arg="114"),
        )

        assert [what for _keys, what in self._live(monkeypatch, *listed)] == [
            "exec nautilus",
            "a binding with no description",
        ]

    def test_no_answer_is_not_an_empty_one(self, monkeypatch):
        monkeypatch.setattr(ctl, "query", lambda what: None)

        assert binds.live() is None
