"""Where the page is in a Chromium window."""

from __future__ import annotations

import ctypes

from PySide6.QtCore import QRectF

from ..win32_structs import RECT
from .win32_window import process_id

# Chromium-family executables. Firefox is deliberately absent: it has
# no `Chrome_RenderWidgetHostHWND` equivalent, so there is nothing to
# find and `browser_viewport()` correctly answers None for it. Matched
# case-insensitively -- Windows filenames are.
BROWSER_PROCESSES = frozenset(
    {"chrome.exe", "msedge.exe", "brave.exe", "vivaldi.exe", "opera.exe"}
)

# The child window Chromium puts the page itself in. Its rect is the
# viewport: everything below the tab strip, the address bar and the
# bookmarks bar, and nothing of them.
RENDER_WIDGET_CLASS = "Chrome_RenderWidgetHostHWND"


def is_browser(hwnd) -> bool:
    return process_name(hwnd).lower() in BROWSER_PROCESSES


def process_name(hwnd) -> str:
    """The executable name owning `hwnd` ("brave.exe"), or "".

    `QueryFullProcessImageNameW` rather than `GetModuleFileNameExW`:
    it needs only PROCESS_QUERY_LIMITED_INFORMATION (0x1000), which a
    normal-integrity process is granted for other normal-integrity
    processes. The fuller right `GetModuleFileNameEx` wants is refused
    for anything elevated, which would make this answer "" for a
    browser started as administrator.
    """
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
    except (AttributeError, OSError):
        return ""
    pid = process_id(user32, hwnd)
    if not pid:
        return ""
    handle = kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return ""
    try:
        buffer = ctypes.create_unicode_buffer(260)
        size = ctypes.c_uint32(len(buffer))
        if not kernel32.QueryFullProcessImageNameW(
            handle, 0, buffer, ctypes.byref(size)
        ):
            return ""
        return buffer.value.rsplit("\\", 1)[-1]
    finally:
        kernel32.CloseHandle(handle)


def viewport_of(user32, hwnd) -> "QRectF | None":
    """The page rect of Chromium window `hwnd`, in physical pixels.

    A Chromium window carries **more than one**
    `Chrome_RenderWidgetHostHWND`, and only one of them is the page.
    Measured on a real browser window:

        render widget  visible=False  rect=(2560,0)   8px below the frame
        render widget  visible=True   rect=(2560,81)  89px below it

    The hidden one starts level with the top of the window -- it would
    take the tab strip and the address bar with it. `IsWindowVisible`
    separates them cleanly, and is the whole of the rule.

    None when the window has no visible one, which is what a
    non-Chromium window and a Chromium window that has not finished
    painting both look like.
    """
    found: list[QRectF] = []

    def _visit(child, _lparam) -> bool:
        rect = _visible_render_widget_rect(user32, child)
        if rect is not None:
            found.append(rect)
        return True

    child_proc = ctypes.WINFUNCTYPE(
        ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p
    )(_visit)
    user32.EnumChildWindows(hwnd, child_proc, 0)
    if not found:
        return None
    # Largest, on the vanishingly rare chance a window carries two
    # visible ones: the page is the biggest thing in a browser window.
    return max(found, key=lambda r: r.width() * r.height())


def _visible_render_widget_rect(user32, hwnd) -> "QRectF | None":
    """`hwnd`'s rect when it is a visible window Chromium draws a page in."""
    buffer = ctypes.create_unicode_buffer(256)
    if not user32.GetClassNameW(hwnd, buffer, len(buffer)):
        return None
    if buffer.value != RENDER_WIDGET_CLASS:
        return None
    if not user32.IsWindowVisible(hwnd):
        return None
    rect = RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    if width <= 0 or height <= 0:
        return None
    return QRectF(rect.left, rect.top, width, height)
