"""The shortcuts of copying text, measuring and recording steps."""

from __future__ import annotations

import ctypes

import pytest

from test_platform_windows_hotkey import FakeUser32Hotkey, patch_windows_hotkey_dll
from snipux import config, handoff, setup_desktop
from snipux.platform import windows
from snipux.platform.windows import hotkey

TEXT, MEASURE, STEPS, DRAW, REPLAY = setup_desktop.TOOLS


class TestWhatIsRemembered:
    def test_copying_text_and_drawing_have_one_to_begin_with(self):
        assert config.load_text_shortcut() == "Control+Alt+C"
        assert config.load_draw_shortcut() == "Control+Alt+D"
        assert config.load_measure_shortcut() is None
        assert config.load_steps_shortcut() is None
        assert config.load_replay_shortcut() is None

    def test_its_default_gives_way_to_one_that_was_chosen(self):
        config.save_shortcut("Control+Alt+C")

        assert config.load_text_shortcut() is None

    @pytest.mark.parametrize("name", ["", "record_", "history_", "text_", "measure_",
                                      "steps_", "replay_"])
    def test_drawings_gives_way_to_any_other_that_has_it(self, name):
        getattr(config, f"save_{name}shortcut")("Control+Alt+D")

        assert config.load_draw_shortcut() is None

    def test_drawings_stays_off_once_turned_off(self):
        config.save_draw_shortcut(None)

        assert config.load_draw_shortcut() is None

    @pytest.mark.parametrize("name", ["text", "measure", "steps", "draw"])
    def test_each_can_be_set_and_turned_off(self, name):
        save = getattr(config, f"save_{name}_shortcut")
        load = getattr(config, f"load_{name}_shortcut")

        save("Super+Shift+F9")
        assert load() == "Super+Shift+F9"
        save(None)
        assert load() is None


class TestOnWindows:
    @pytest.fixture
    def user32(self, monkeypatch):
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)
        return user32

    def test_it_is_held_until_it_is_let_go(self, user32):
        current = windows.WindowsPlatform()

        assert current.bind_tool_shortcut(TEXT).startswith("Bound Control+Alt+C")
        assert current.holds_tool_shortcut(TEXT)
        assert not current.holds_tool_shortcut(MEASURE)

        current.unbind_tool_shortcut(TEXT)
        assert not current.holds_tool_shortcut(TEXT)
        assert user32.unregistered == [hotkey.TEXT_HOTKEY_ID]

    def test_drawing_is_bound_from_the_start(self, user32):
        current = windows.WindowsPlatform()

        assert current.bind_tool_shortcut(DRAW).startswith("Bound Control+Alt+D")
        assert current.holds_tool_shortcut(DRAW)

    def test_one_that_is_off_is_not_bound(self, user32):
        assert "off" in windows.WindowsPlatform().bind_tool_shortcut(STEPS)
        assert user32.registered == []

    def test_its_press_says_which_it_is(self):
        pressed = []
        heard = hotkey.HotkeyEventFilter(
            lambda: None, lambda: None, lambda: None, pressed.append
        )

        for id_ in (hotkey.TEXT_HOTKEY_ID, hotkey.STEPS_HOTKEY_ID, hotkey.DRAW_HOTKEY_ID):
            message = hotkey._MSG(message=hotkey._WM_HOTKEY, wParam=id_)
            heard.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(message))

        assert pressed == ["text", "steps", "draw"]


def test_each_is_forwarded_without_loading_qt():
    for tool in setup_desktop.TOOLS:
        assert handoff.TOOL_REQUESTS[tool.name] == tool.request
