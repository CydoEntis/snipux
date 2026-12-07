"""Window geometry from Win32, for window-selection mode on Windows."""

from __future__ import annotations

import ctypes

from PySide6.QtCore import QRectF

from snipux import platform

from .. import win32_screens
from . import chromium, win32_window
from .window_list import WindowList


class WindowsWindowGeometryProvider(WindowList):
    """Real per-window geometry source for Windows' window-selection mode
    (SNX-90).

    Unlike X11 -- where a client cannot enumerate other windows itself on
    Wayland, so `wmctrl`/`xwininfo` have to ask a window manager instead --
    Windows has no such restriction: `EnumWindows` answers directly, via
    `ctypes`, no new dependency (per CLAUDE.md).

    Several Windows-specific wrinkles decide whether the result actually
    looks right:

    * `GetWindowRect` includes the invisible resize border DWM draws
      around a modern window (a few pixels of dead space for resize
      grabbing that is not part of what the user sees) -- padding the
      snapped selection out unless the *extended frame bounds* DWM tracks
      separately (`DwmGetWindowAttribute` with
      `DWMWA_EXTENDED_FRAME_BOUNDS`) are used instead. `GetWindowRect` is
      only a fallback, for the rare case `DwmGetWindowAttribute` itself
      fails.
    * A window can be enumerated by `EnumWindows` while hidden, minimised,
      or cloaked (DWM hides a window this way during a virtual-desktop
      switch or a suspended UWP app, without closing it) -- all three are
      dropped here, or the picker would snap to something the user cannot
      see.
    * The shell's own desktop and workspace windows (Progman/WorkerW,
      hosting the desktop icons/wallpaper) and the taskbar
      (Shell_TrayWnd/Shell_SecondaryTrayWnd) are real, visible,
      non-minimised top-level windows -- they pass every check above and
      would otherwise be offered as pickable "windows" (SNX-94: probing an
      empty area of the desktop returned the entire virtual desktop, as
      wide as every monitor combined, as though it were one). Excluded by
      class name (`is_shell_window`), since that is what actually
      identifies them -- there is no visibility flag or attribute that
      says "this is shell chrome, not an application".
    * As a second, independent line of defense, a window whose rect is
      larger than the monitor it sits on is never offered either
      (`is_larger_than_its_monitor`) -- Progman/WorkerW would already
      fail this (they span the whole virtual desktop, wider than any one
      monitor), but this also catches anything else sized past its own
      monitor without happening to be one of the four named shell
      classes. A window exactly the size of the monitor it's on -- a
      genuine full-screen window, e.g. a borderless game -- is not
      "larger than" it and passes this check.
    """

    def is_available(self) -> bool:
        return platform.is_windows()

    def browser_viewport(self) -> "tuple[str, QRectF] | None":
        """`(tab title, absolute logical viewport rect)` for the frontmost
        browser window, or None when there is not one.

        The frontmost *browser* rather than the foreground window, because
        by the time the user is choosing a capture mode the foreground
        window is snipux's own overlay. `EnumWindows` visits in Z-order, so
        the first Chromium window it reaches is the one the user was
        looking at.

        Windows belonging to this process are skipped by PID. The overlay
        would usually be dropped anyway -- it spans the whole virtual
        desktop, which `is_larger_than_its_monitor` already rejects -- but
        "usually" is not a thing to rely on for correctness.

        The title is the window's, and on every Chromium browser that *is*
        the focused tab's title. It is returned unparsed: stripping the
        trailing " - Brave" would be a per-browser guess, and the caller
        wants it to label a capture, not to identify a page.
        """
        if not self.is_available():
            return None
        try:
            user32 = ctypes.windll.user32
            dwmapi = ctypes.windll.dwmapi
            kernel32 = ctypes.windll.kernel32
        except (AttributeError, OSError):
            return None

        own_pid = kernel32.GetCurrentProcessId()
        mapping = win32_screens.monitor_map()
        found: list[tuple[str, QRectF]] = []

        def visit(hwnd) -> bool:
            if found:
                return False  # Z-order: the first match is the frontmost
            viewport = self._browser_page(user32, dwmapi, own_pid, hwnd)
            if viewport is None:
                return True
            found.append((
                win32_window.window_title(user32, hwnd),
                win32_screens.to_logical(viewport, mapping),
            ))
            return False

        win32_window.enum_windows(user32, visit)
        return found[0] if found else None

    @staticmethod
    def _browser_page(user32, dwmapi, own_pid: int, hwnd) -> "QRectF | None":
        """The page rect (physical pixels) of `hwnd`, where it is another
        process's browser window that can be seen."""
        if win32_window.is_hidden(user32, dwmapi, hwnd):
            return None
        if win32_window.process_id(user32, hwnd) == own_pid:
            return None
        if not chromium.is_browser(hwnd):
            return None
        return chromium.viewport_of(user32, hwnd)

    def active_window(self) -> "tuple[str, QRectF] | None":
        """`(title, absolute logical frame rect)` of the foreground window,
        or None when it is not one to take.

        `GetForegroundWindow`, asked while the overlay is still hidden (see
        `GeometryProvider.active_window`), so it is still the user's window.
        The rect is `frame_bounds`, the same extended frame bounds a
        Window-mode pick of that window gives: the frame DWM draws, without
        the invisible resize border `GetWindowRect` adds around it.

        None when the foreground window belongs to this process -- Settings,
        say -- or is the shell's desktop or taskbar. Neither is walked past
        to the window behind it. That would be a guess at what the user
        meant, where a greyed row with its reason is not. Hidden, minimised
        and cloaked windows are refused for `list_windows`' reasons.

        `is_larger_than_its_monitor` is deliberately not applied. In the
        hover list it guards against shell windows spanning the desktop,
        which are refused by class here anyway, so all it could add is
        refusing a window the user has sized past their monitor -- and the
        overlay clips to the frame for that.
        """
        if not self.is_available():
            return None
        try:
            user32 = ctypes.windll.user32
            dwmapi = ctypes.windll.dwmapi
            kernel32 = ctypes.windll.kernel32
        except (AttributeError, OSError):
            return None

        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        if win32_window.process_id(user32, hwnd) == kernel32.GetCurrentProcessId():
            return None
        if win32_window.is_hidden(user32, dwmapi, hwnd):
            return None
        if win32_window.is_shell_window(user32, hwnd):
            return None
        rect = win32_window.frame_bounds(dwmapi, user32, hwnd)
        if rect is None:
            return None
        # Physical pixels until this line, like every Win32 rect here (see
        # `win32_screens.monitor_map`), and converted at the one place it
        # leaves the class.
        return win32_window.window_title(user32, hwnd), win32_screens.to_logical(rect)

    def _list_windows_uncached(self) -> list[tuple[str, QRectF]]:
        """(title, absolute logical rect) for every visible, non-minimised,
        non-cloaked top-level window, topmost first.

        `EnumWindows` already visits windows in top-to-bottom Z-order, so
        -- unlike `XwininfoWindowGeometryProvider`, which has to reverse
        `xwininfo`'s bottom-first order -- no re-sorting is needed to make
        "the topmost window wins" (window_at()'s first match) true.
        """
        if not self.is_available():
            return []
        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi

        windows: list[tuple[str, QRectF]] = []
        # Built once per enumeration, not per window: it walks every
        # monitor and this runs for every window on screen.
        mapping = win32_screens.monitor_map()

        def visit(hwnd) -> bool:
            rect = self._pickable_rect(user32, dwmapi, hwnd)
            if rect is not None:
                # Converted here, at the one place a rect leaves this class.
                windows.append((
                    win32_window.window_title(user32, hwnd),
                    win32_screens.to_logical(rect, mapping),
                ))
            return True  # keep enumerating

        win32_window.enum_windows(user32, visit)
        return windows

    @staticmethod
    def _pickable_rect(user32, dwmapi, hwnd) -> "QRectF | None":
        """`hwnd`'s frame in physical pixels, or None when it is nothing a
        user could mean by "window"."""
        if win32_window.is_hidden(user32, dwmapi, hwnd):
            return None
        if win32_window.is_shell_window(user32, hwnd):
            return None
        rect = win32_window.frame_bounds(dwmapi, user32, hwnd)
        if rect is None:
            return None
        # Physical against physical: it stays correct only while neither
        # side has been converted to logical pixels.
        if win32_window.is_larger_than_its_monitor(user32, hwnd, rect):
            return None
        return rect
