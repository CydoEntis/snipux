"""Putting a program behind the ones somebody is looking at."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

# processthreadsapi.h and winbase.h.
_PROCESS_SET_INFORMATION = 0x0200
_BELOW_NORMAL_PRIORITY_CLASS = 0x00004000


def give_way(pid: int) -> None:
    try:
        kernel = ctypes.windll.kernel32
    except AttributeError:
        return
    # A handle is a pointer, which ctypes would cut to 32 bits.
    kernel.OpenProcess.restype = wintypes.HANDLE
    process = kernel.OpenProcess(_PROCESS_SET_INFORMATION, False, wintypes.DWORD(pid))
    if process:
        kernel.SetPriorityClass(wintypes.HANDLE(process), _BELOW_NORMAL_PRIORITY_CLASS)
        kernel.CloseHandle(wintypes.HANDLE(process))
