"""What Windows is asked of Snipux's own windows."""

import ctypes
from types import SimpleNamespace

import pytest

from snipux.platform import darwin, linux, Platform, windows
from snipux.platform.windows import foreground, window_attributes


class _FakeUser32Affinity:
    """Stand-in for `ctypes.windll.user32`, covering only
    `SetWindowDisplayAffinity` -- the one call
    `WindowsPlatform.exclude_from_capture` makes.

    `result` is what the real function returns: non-zero for success, zero
    for a refusal. It does not raise on failure, which is the whole reason
    the production code checks the return value.
    """

    def __init__(self, result=1):
        self._result = result
        self.calls: list[tuple[int, int]] = []

    def SetWindowDisplayAffinity(self, hwnd, affinity):
        self.calls.append((hwnd.value, affinity.value))
        return self._result


class _FakeNativeWidget:
    """A widget stand-in exposing only `winId()`.

    A real `QWidget` has no native handle under the offscreen QPA platform,
    so the hwnd it would hand over is not a thing this suite can produce --
    and the value itself is opaque anyway; what matters is that it reaches
    user32 unchanged.
    """

    def __init__(self, hwnd):
        self._hwnd = hwnd

    def winId(self):
        if isinstance(self._hwnd, Exception):
            raise self._hwnd
        return self._hwnd


class TestWindowsKeepsItsOwnChromeOutOfARecording:
    """`SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)` -- Windows
    is the one platform that can leave the recording bar visible on screen
    and absent from the file, so placement no longer has to be the only
    thing keeping it out.
    """

    def test_a_shown_window_is_marked_and_the_handle_reaches_user32(self, monkeypatch):
        user32 = _FakeUser32Affinity()
        monkeypatch.setattr(
            ctypes, "windll", SimpleNamespace(user32=user32), raising=False
        )

        assert windows.WindowsPlatform().exclude_from_capture(
            _FakeNativeWidget(0x7FFF_1234_5678)
        )
        [(hwnd, _affinity)] = user32.calls
        # Pointer-sized, not truncated to a C int -- an hwnd on 64-bit
        # Windows does not fit in one.
        assert hwnd == 0x7FFF_1234_5678

    def test_it_asks_to_be_removed_from_the_capture_not_blanked_in_it(self, monkeypatch):
        # WDA_MONITOR (0x1) sits one bit away from WDA_EXCLUDEFROMCAPTURE
        # (0x11) and blanks the window to *black* in the capture instead of
        # removing it -- worse than leaving it visible, and a silent
        # substitution if the constant is ever "corrected".
        user32 = _FakeUser32Affinity()
        monkeypatch.setattr(
            ctypes, "windll", SimpleNamespace(user32=user32), raising=False
        )

        windows.WindowsPlatform().exclude_from_capture(_FakeNativeWidget(42))
        [(_hwnd, affinity)] = user32.calls
        assert affinity == 0x00000011

    def test_a_refusal_is_reported_rather_than_assumed(self, monkeypatch):
        # Failure is a returned zero, not an exception. A caller that
        # believed this had worked would place the bar over the region.
        user32 = _FakeUser32Affinity(result=0)
        monkeypatch.setattr(
            ctypes, "windll", SimpleNamespace(user32=user32), raising=False
        )

        assert windows.WindowsPlatform().exclude_from_capture(_FakeNativeWidget(42)) is False

    def test_a_window_with_no_native_handle_is_left_alone(self, monkeypatch):
        # Never shown, or already destroyed: nothing to mark, and nothing on
        # screen to contaminate a recording either.
        user32 = _FakeUser32Affinity()
        monkeypatch.setattr(
            ctypes, "windll", SimpleNamespace(user32=user32), raising=False
        )

        widget = _FakeNativeWidget(RuntimeError("wrapped C/C++ object has been deleted"))
        assert windows.WindowsPlatform().exclude_from_capture(widget) is False
        assert user32.calls == []

    def test_a_zero_handle_is_not_passed_on(self, monkeypatch):
        user32 = _FakeUser32Affinity()
        monkeypatch.setattr(
            ctypes, "windll", SimpleNamespace(user32=user32), raising=False
        )

        assert windows.WindowsPlatform().exclude_from_capture(_FakeNativeWidget(0)) is False
        assert user32.calls == []

    def test_every_other_platform_says_plainly_that_it_cannot(self):
        # Linux has no equivalent -- introspected, not assumed:
        # org.gnome.Shell.Screencast's ScreencastArea takes draw-cursor and
        # framerate and nothing else, and it captures the composited output.
        # Callers must keep placing chrome correctly on the strength of this
        # answer.
        assert linux.LinuxPlatform().exclude_from_capture(_FakeNativeWidget(42)) is False
        assert darwin.DarwinPlatform().exclude_from_capture(_FakeNativeWidget(42)) is False


class _FakeUser32Stacking:
    """`SetWindowPos`, recorded."""

    def __init__(self):
        self.calls: list[tuple] = []

    def SetWindowPos(self, hwnd, after, x, y, width, height, flags):
        self.calls.append((hwnd.value, after.value, flags.value))
        return 1


class TestTheRecordingBarStaysInFront:
    """A borderless full-screen game can be always-on-top as well, and the
    last one activated is in front: the bar is put back each tick."""

    def test_it_goes_back_to_the_top_without_taking_the_keyboard(self, monkeypatch):
        user32 = _FakeUser32Stacking()
        monkeypatch.setattr(ctypes, "windll", SimpleNamespace(user32=user32), raising=False)

        windows.WindowsPlatform().keep_on_top(_FakeNativeWidget(42))

        [(hwnd, after, flags)] = user32.calls
        assert hwnd == 42
        # HWND_TOPMOST, as a pointer-sized -1.
        assert after == ctypes.c_void_p(-1).value
        swp_noactivate, swp_nomove, swp_nosize = 0x0010, 0x0002, 0x0001
        assert flags & swp_noactivate
        assert flags & swp_nomove and flags & swp_nosize

    def test_a_window_with_no_native_handle_is_left_alone(self, monkeypatch):
        user32 = _FakeUser32Stacking()
        monkeypatch.setattr(ctypes, "windll", SimpleNamespace(user32=user32), raising=False)

        windows.WindowsPlatform().keep_on_top(_FakeNativeWidget(RuntimeError("deleted")))

        assert user32.calls == []

    def test_elsewhere_it_does_nothing(self):
        assert linux.LinuxPlatform().keep_on_top(_FakeNativeWidget(42)) is None


class _FakeUser32:
    """Just enough of user32 to watch what `take_foreground` does with it.

    `foreground` is what GetForegroundWindow reports; `grants` decides
    whether SetForegroundWindow is allowed to change it, which is the whole
    behaviour being worked around.
    """

    def __init__(self, foreground=4242, owner_thread=99, grants=True):
        self.foreground = foreground
        self.owner_thread = owner_thread
        self.grants = grants
        self.attached = []
        self.calls = []

    def GetForegroundWindow(self):  # noqa: N802 - Win32 spelling
        return self.foreground

    def GetWindowThreadProcessId(self, hwnd, _pid):  # noqa: N802
        return self.owner_thread

    def AttachThreadInput(self, theirs, ours, attach):  # noqa: N802
        self.attached.append((theirs, ours, bool(attach)))
        return 1

    def BringWindowToTop(self, hwnd):  # noqa: N802
        self.calls.append(("BringWindowToTop", hwnd))
        return 1

    def SetForegroundWindow(self, hwnd):  # noqa: N802
        self.calls.append(("SetForegroundWindow", hwnd))
        if self.grants:
            self.foreground = hwnd
        return 1 if self.grants else 0

    def SetFocus(self, hwnd):  # noqa: N802
        self.calls.append(("SetFocus", hwnd))
        return hwnd


class _FakeKernel32:
    def GetCurrentThreadId(self):  # noqa: N802
        return 7


class _FakeWindll:
    def __init__(self, user32):
        self.user32 = user32
        self.kernel32 = _FakeKernel32()


class TestTakingTheKeyboard:
    """Qt's `activateWindow()` is a request, and Windows refuses it from a
    process that is neither in front nor the one that received the last
    input -- which snipux never is, because a global hotkey wakes it while
    something else has the foreground.

    Measured before this existed: the overlay was fullscreen and on top,
    and `GetForegroundWindow()` still named the window behind it, so every
    keystroke went there and no shortcut in the application worked.
    """

    def _with_user32(self, monkeypatch, user32):
        # raising=False: `ctypes.windll` only exists on Windows, so without
        # it every test here passes on the Windows runner and dies on the
        # Ubuntu one with AttributeError -- which is precisely the shape
        # CLAUDE.md's "fake the platform so the test answers the same on
        # both runners" exists to stop. The fake supplies the attribute on
        # the platform that has none, and monkeypatch removes it again.
        monkeypatch.setattr(ctypes, "windll", _FakeWindll(user32), raising=False)
        return user32

    def test_the_default_is_that_nothing_more_is_needed(self):
        # Linux honours activateWindow(), so the caller's own call already
        # did it and the seam reports so rather than pretending to act.
        assert Platform.take_keyboard_focus(object(), object()) is True

    def test_it_asks_for_the_foreground_and_says_it_got_it(self, monkeypatch):
        user32 = self._with_user32(monkeypatch, _FakeUser32())

        assert foreground.take_foreground(1234) is True
        assert ("SetForegroundWindow", 1234) in user32.calls

    def test_a_refusal_is_reported_rather_than_assumed(self, monkeypatch):
        # The point of reading GetForegroundWindow back: SetForegroundWindow
        # can return without having changed anything.
        self._with_user32(monkeypatch, _FakeUser32(grants=False))

        assert foreground.take_foreground(1234) is False

    def test_it_borrows_the_other_threads_input_queue_and_gives_it_back(
        self, monkeypatch
    ):
        # Attached for the duration and detached afterwards: two input
        # queues left joined outlive the call and make the other
        # application's typing this process's problem too.
        user32 = self._with_user32(monkeypatch, _FakeUser32())

        foreground.take_foreground(1234)

        assert user32.attached == [(99, 7, True), (99, 7, False)]

    def test_it_detaches_even_when_a_call_raises(self, monkeypatch):
        user32 = _FakeUser32()

        def boom(_hwnd):
            raise OSError("SetForegroundWindow exploded")

        user32.SetForegroundWindow = boom
        self._with_user32(monkeypatch, user32)

        with pytest.raises(OSError):
            foreground.take_foreground(1234)

        assert user32.attached == [(99, 7, True), (99, 7, False)]

    def test_already_in_front_is_left_alone(self, monkeypatch):
        user32 = self._with_user32(monkeypatch, _FakeUser32(foreground=1234))

        assert foreground.take_foreground(1234) is True
        assert user32.attached == [], "nothing to borrow when it is already ours"
        assert user32.calls == []

    def test_a_window_with_no_handle_yet_is_a_note_not_a_crash(self, monkeypatch, capsys):
        class NoHandle:
            def winId(self):
                raise RuntimeError("wrapped C/C++ object has been deleted")

        assert windows.WindowsPlatform().take_keyboard_focus(NoHandle()) is False
        assert "could not read the window handle" in capsys.readouterr().out


class TestWindowsSkipsTheOverlaysOpeningAnimation:
    """Windows has no GNOME zoom-in to hide, so the overlay should show at
    once instead of waiting out the reveal delay -- but only when DWM
    actually agreed to skip its own transition."""

    class _Dwm:
        def __init__(self, result):
            self.result = result
            self.calls = []

        def DwmSetWindowAttribute(self, hwnd, attribute, value, size):
            self.calls.append((hwnd.value, attribute))
            return self.result

    class _Widget:
        def winId(self):
            return 4242

    def _patch(self, monkeypatch, result):
        dwm = self._Dwm(result)
        monkeypatch.setattr(ctypes, "windll", SimpleNamespace(dwmapi=dwm), raising=False)
        return dwm

    def test_it_turns_transitions_off_on_the_overlays_own_window(self, monkeypatch):
        dwm = self._patch(monkeypatch, 0)

        assert windows.WindowsPlatform().skip_map_animation(self._Widget()) is True
        assert dwm.calls == [(4242, window_attributes._DWMWA_TRANSITIONS_FORCEDISABLED)]

    def test_a_refusal_keeps_the_reveal_delay(self, monkeypatch):
        self._patch(monkeypatch, -2147024809)  # E_INVALIDARG

        assert windows.WindowsPlatform().skip_map_animation(self._Widget()) is False
