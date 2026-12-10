"""The global hotkey on Windows (SNX-91).

Against a fake `ctypes.windll.user32`, the same `_patch_win32_dll`-style
pattern the capture tests use, rather than actually grabbing a system-wide
hotkey on whatever machine runs the suite.
"""

import ctypes
import sys
from types import SimpleNamespace

import pytest

from snipux import recording, setup_desktop
from snipux.platform import windows
from snipux.platform.windows import accelerators, hotkey


class FakeUser32Hotkey:
    """Stand-in for `ctypes.windll.user32`, covering only what
    `WindowsPlatform.bind_shortcut`/`unbind_shortcut` call:
    `RegisterHotKey`/`UnregisterHotKey`. `already_registered_ids` simulates
    another application already owning a given (modifiers, vk) pair --
    `RegisterHotKey` returns 0 and a real `GetLastError()` would report
    `ERROR_HOTKEY_ALREADY_REGISTERED` (1409) for it, so this fake reports
    the same error code windows.py actually reads.
    """

    _ERROR_HOTKEY_ALREADY_REGISTERED = 1409

    def __init__(self, clashing=(), fail_unregister=False):
        self._clashing = set(clashing)
        self._fail_unregister = fail_unregister
        self.registered: list[tuple] = []
        self.unregistered: list[int] = []
        self.last_error = 0

    def RegisterHotKey(self, hwnd, hotkey_id, modifiers, vk):
        if (modifiers, vk) in self._clashing:
            self.last_error = self._ERROR_HOTKEY_ALREADY_REGISTERED
            return 0
        self.registered.append((hotkey_id, modifiers, vk))
        self.last_error = 0
        return 1

    def UnregisterHotKey(self, hwnd, hotkey_id):
        self.unregistered.append(hotkey_id)
        return 0 if self._fail_unregister else 1


def patch_windows_hotkey_dll(monkeypatch, user32):
    """Points `ctypes.windll.user32`/`.GetLastError` at the given
    fake -- `raising=False` because `ctypes.windll` doesn't exist at all off
    Windows, and this suite runs on both (mirrors test_capture.py's
    `_patch_win32_dll`).
    """
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(user32=user32), raising=False)
    monkeypatch.setattr(ctypes, "GetLastError", lambda: user32.last_error, raising=False)


class TestWindowsPlatform:
    """AC: the resident app registers a global hotkey on Windows, defaulting
    to Ctrl+Alt+S; a clash with another application's own hotkey is reported
    by name rather than swallowed; changing the shortcut re-registers it
    (releasing the old one first) rather than holding both.
    """

    _MOD_CONTROL = 0x0002
    _MOD_ALT = 0x0001
    _MOD_NOREPEAT = 0x4000
    _VK_S = ord("S")

    def test_binds_the_default_shortcut(self, monkeypatch, tmp_path):
        monkeypatch.setattr(setup_desktop, "config_path", lambda config_dir=None: tmp_path / "x")
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)

        result = windows.WindowsPlatform().bind_shortcut()

        assert "Bound Control+Alt+S" in result
        [(hotkey_id, modifiers, vk)] = user32.registered
        assert vk == self._VK_S
        assert modifiers == self._MOD_CONTROL | self._MOD_ALT | self._MOD_NOREPEAT

    def test_bind_shortcut_accepts_an_explicit_shortcut(self, monkeypatch):
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)

        result = windows.WindowsPlatform().bind_shortcut("Shift+F9")

        assert "Bound Shift+F9" in result
        [(_id, modifiers, vk)] = user32.registered
        assert modifiers == 0x0004 | self._MOD_NOREPEAT  # MOD_SHIFT
        assert vk == 0x78  # VK_F9

    def test_records_the_bound_shortcut_on_success(self, monkeypatch):
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)
        platform_ = windows.WindowsPlatform()

        platform_.bind_shortcut("Control+Alt+S")

        assert platform_.registered_shortcut == "Control+Alt+S"

    def test_a_clash_is_reported_by_name_rather_than_swallowed(self, monkeypatch):
        modifiers = self._MOD_CONTROL | self._MOD_ALT | self._MOD_NOREPEAT
        user32 = FakeUser32Hotkey(clashing={(modifiers, self._VK_S)})
        patch_windows_hotkey_dll(monkeypatch, user32)
        platform_ = windows.WindowsPlatform()

        result = platform_.bind_shortcut("Control+Alt+S")

        assert "Control+Alt+S" in result
        assert "already in use" in result
        # Never raised (RegisterHotKey failing is documented, expected
        # behaviour for a real clash, not a bug) and nothing is left
        # thinking it holds a registration it doesn't.
        assert platform_.registered_shortcut is None

    def test_rebinding_releases_the_previous_shortcut_first(self, monkeypatch):
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)
        platform_ = windows.WindowsPlatform()
        platform_.bind_shortcut("Control+Alt+S")

        platform_.bind_shortcut("Control+Alt+X")

        assert user32.unregistered == [1]
        assert [vk for _id, _mod, vk in user32.registered] == [ord("S"), ord("X")]
        assert platform_.registered_shortcut == "Control+Alt+X"

    def test_an_unmappable_key_is_reported_without_touching_the_dll(self, monkeypatch):
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)

        result = windows.WindowsPlatform().bind_shortcut("Control+Alt+PrintThisIsNotAKey")

        assert "not a key combination" in result
        assert user32.registered == []

    def test_an_invalid_shortcut_is_reported_without_touching_the_dll(self, monkeypatch):
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)

        # No modifier at all -- validate_shortcut() rejects it before this
        # ever reaches RegisterHotKey, the same "a bare key would swallow
        # that key desktop-wide" reasoning setup_desktop already states.
        result = windows.WindowsPlatform().bind_shortcut("S")

        assert "Could not bind" in result
        assert user32.registered == []

    def test_unbind_when_nothing_is_registered_does_not_touch_the_dll(self, monkeypatch):
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)

        result = windows.WindowsPlatform().unbind_shortcut()

        assert "No Snipux shortcut is currently registered" in result
        assert user32.unregistered == []

    def test_unbind_releases_a_registered_shortcut(self, monkeypatch):
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)
        platform_ = windows.WindowsPlatform()
        platform_.bind_shortcut("Control+Alt+S")

        result = platform_.unbind_shortcut()

        assert "Released Control+Alt+S" in result
        assert user32.unregistered == [1]
        assert platform_.registered_shortcut is None

    def test_unbind_failure_is_reported_rather_than_raised(self, monkeypatch):
        user32 = FakeUser32Hotkey(fail_unregister=True)
        patch_windows_hotkey_dll(monkeypatch, user32)
        platform_ = windows.WindowsPlatform()
        platform_.bind_shortcut("Control+Alt+S")

        result = platform_.unbind_shortcut()

        assert "Could not release" in result

    def test_build_recording_registry_delegates_to_recording(self, monkeypatch):
        sentinel = object()
        monkeypatch.setattr(recording, "build_windows_registry", lambda: sentinel)

        assert windows.WindowsPlatform().build_recording_registry() is sentinel


class TestFindShortcutConflict:
    """SNX-93: the Windows answer to `setup_desktop.
    find_shortcut_conflicts_named()`'s GNOME-only check, which Settings'
    conflict banner and Save button both call on Windows instead. AC: the
    Windows Snipping Tool's own Win+Shift+S is named without needing to
    touch the DLL at all; anything else is only visible by actually
    probing `RegisterHotKey`, which must always release what it just
    grabbed rather than leaving it held.
    """

    _MOD_CONTROL = 0x0002
    _MOD_ALT = 0x0001
    _MOD_NOREPEAT = 0x4000
    _VK_S = ord("S")
    _PROBE_ID = 2

    def test_the_snipping_tools_own_shortcut_is_named_without_touching_the_dll(
        self, monkeypatch
    ):
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)

        result = windows.WindowsPlatform().find_shortcut_conflict("Super+Shift+S")

        assert result == "the Windows Snipping Tool"
        assert user32.registered == []

    def test_print_screen_registers_with_nothing_held(self, monkeypatch):
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)

        message = windows.WindowsPlatform().bind_shortcut("Print")

        assert message.startswith("Bound Print")
        assert [entry[-2:] for entry in user32.registered] == [(self._MOD_NOREPEAT, 0x2C)]

    @pytest.mark.parametrize("opens_it", [True, False])
    def test_print_screen_given_to_the_snipping_tool_is_said(self, monkeypatch, opens_it):
        patch_windows_hotkey_dll(monkeypatch, FakeUser32Hotkey())
        monkeypatch.setattr(hotkey, "print_screen_opens_snipping_tool", lambda: opens_it)

        result = windows.WindowsPlatform().find_shortcut_conflict("Print")

        assert (result is not None and "Snipping Tool" in result) is opens_it

    def test_a_shortcut_another_application_holds_is_reported_by_name(self, monkeypatch):
        modifiers = self._MOD_CONTROL | self._MOD_ALT | self._MOD_NOREPEAT
        user32 = FakeUser32Hotkey(clashing={(modifiers, self._VK_S)})
        patch_windows_hotkey_dll(monkeypatch, user32)

        result = windows.WindowsPlatform().find_shortcut_conflict("Control+Alt+S")

        assert result == "another application"

    def test_a_free_shortcut_is_reported_as_none(self, monkeypatch):
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)

        result = windows.WindowsPlatform().find_shortcut_conflict("Control+Alt+S")

        assert result is None

    def test_probing_a_free_shortcut_releases_it_again(self, monkeypatch):
        # A pure check, not a bind -- it must never actually hold the key.
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)

        windows.WindowsPlatform().find_shortcut_conflict("Control+Alt+S")

        assert [id_ for id_, _mod, _vk in user32.registered] == [self._PROBE_ID]
        assert user32.unregistered == [self._PROBE_ID]

    def test_the_probe_never_collides_with_snipuxs_own_held_registration(self, monkeypatch):
        # The real, held registration uses _HOTKEY_ID (1); the probe must
        # use a different id so checking some other candidate never
        # unregisters the shortcut snipux is actually holding.
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)
        platform_ = windows.WindowsPlatform()
        platform_.bind_shortcut("Control+Alt+S")

        platform_.find_shortcut_conflict("Shift+F9")

        # Only the probe (id 2) was released; the real registration (id 1)
        # was never touched.
        assert user32.unregistered == [self._PROBE_ID]
        assert platform_.registered_shortcut == "Control+Alt+S"

    def test_the_shortcut_snipux_already_holds_is_not_a_conflict_with_itself(
        self, monkeypatch
    ):
        # Without this check, probing the combination snipux is already
        # bound to would find its own live registration and misreport it
        # as taken by "another application".
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)
        platform_ = windows.WindowsPlatform()
        platform_.bind_shortcut("Control+Alt+S")
        registered_before = list(user32.registered)

        result = platform_.find_shortcut_conflict("Control+Alt+S")

        assert result is None
        # No probe registration was even attempted.
        assert user32.registered == registered_before

    def test_an_unmappable_key_is_reported_without_touching_the_dll(self, monkeypatch):
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)

        result = windows.WindowsPlatform().find_shortcut_conflict(
            "Control+Alt+PrintThisIsNotAKey"
        )

        assert result is None
        assert user32.registered == []

    def test_not_a_shortcut_at_all_is_reported_without_touching_the_dll(self, monkeypatch):
        user32 = FakeUser32Hotkey()
        patch_windows_hotkey_dll(monkeypatch, user32)

        result = windows.WindowsPlatform().find_shortcut_conflict("")

        assert result is None
        assert user32.registered == []


class TestAcceleratorToWin32:
    """`accelerator_to_win32` -- the pure translation `bind_shortcut` builds
    on -- exercised directly so its edge cases (an unmappable key, a
    function key, a single digit) don't need a fake DLL to reach.
    """

    def test_a_single_letter_needs_no_lookup_table(self):
        assert accelerators.accelerator_to_win32("Control+Alt+S") == (
            0x0002 | 0x0001 | 0x4000,
            ord("S"),
        )

    def test_a_digit(self):
        assert accelerators.accelerator_to_win32("Control+1") == (0x0002 | 0x4000, ord("1"))

    def test_a_function_key(self):
        assert accelerators.accelerator_to_win32("Super+F12") == (0x0008 | 0x4000, 0x70 + 11)

    def test_a_named_key(self):
        assert accelerators.accelerator_to_win32("Alt+Print") == (0x0001 | 0x4000, 0x2C)

    def test_an_unmappable_key_is_none(self):
        assert accelerators.accelerator_to_win32("Control+NotAKey") is None

    def test_not_a_shortcut_at_all_is_none(self):
        assert accelerators.accelerator_to_win32("") is None


class TestHotkeyEventFilter:
    """AC: the hotkey works while another application has focus -- this is
    the mechanism that makes that true. `RegisterHotKey(None, ...)` posts
    `WM_HOTKEY` to this thread's message queue rather than to any window of
    ours, and this is the only hook (`QAbstractNativeEventFilter`) this
    process has into that queue.
    """

    @staticmethod
    def _msg_address(message: int) -> int:
        msg = hotkey._MSG(message=message)
        # Kept alive on the returned closure's behalf by the caller holding
        # a reference to `msg` -- see each test below.
        return msg, ctypes.addressof(msg)

    def test_is_available_only_on_windows(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        assert hotkey.HotkeyEventFilter.is_available() is True

        monkeypatch.setattr(sys, "platform", "linux")
        assert hotkey.HotkeyEventFilter.is_available() is False

    def test_calls_on_triggered_for_a_wm_hotkey_message(self):
        calls = []
        filter_ = hotkey.HotkeyEventFilter(lambda: calls.append("triggered"))
        msg, address = self._msg_address(hotkey._WM_HOTKEY)

        result = filter_.nativeEventFilter(b"windows_generic_MSG", address)

        assert calls == ["triggered"]
        # Never claims to have handled the message -- see nativeEventFilter's
        # own docstring for why.
        assert result == (False, 0)

    def test_ignores_any_other_message(self):
        calls = []
        filter_ = hotkey.HotkeyEventFilter(lambda: calls.append("triggered"))
        msg, address = self._msg_address(0x0010)  # WM_CLOSE, not WM_HOTKEY

        filter_.nativeEventFilter(b"windows_generic_MSG", address)

        assert calls == []

    def test_ignores_a_non_windows_event_type(self):
        calls = []
        filter_ = hotkey.HotkeyEventFilter(lambda: calls.append("triggered"))
        msg, address = self._msg_address(hotkey._WM_HOTKEY)

        # A non-Windows-message native event (e.g. an X11/Wayland one on
        # some other platform's dispatcher) must never be read as a MSG
        # struct -- the address wouldn't even mean the same thing.
        filter_.nativeEventFilter(b"some_other_event_type", address)

        assert calls == []
