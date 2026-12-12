"""The Windows `Platform`, one file per facility of the OS.

`default_save_folder` is still not implemented -- it raises
`UnimplementedPlatformError` naming itself and "Windows", rather than silently
doing nothing or pretending Linux's `~/Pictures` means anything here.

Nothing here imports a Windows-only module at its top: every module loads on
every OS, and the tests drive them there against fakes.
"""

from .console import reattach_console
from .hotkey import HotkeyEventFilter
from .launcher import windowless_launcher
from .stdio import fill_in_standard_pipes, keep_children_off_stdout
from .windows_platform import WindowsPlatform

__all__ = [
    "HotkeyEventFilter",
    "WindowsPlatform",
    "fill_in_standard_pipes",
    "keep_children_off_stdout",
    "reattach_console",
    "windowless_launcher",
]
