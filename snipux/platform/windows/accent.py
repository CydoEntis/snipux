"""The accent colour from Windows' own settings."""

from __future__ import annotations

try:
    import winreg
except ImportError:
    winreg = None

_KEY = r"Software\Microsoft\Windows\DWM"


def desktop_accent() -> str | None:
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _KEY) as key:
            value, _kind = winreg.QueryValueEx(key, "AccentColor")
    except OSError:
        return None
    return _hex(value) if isinstance(value, int) else None


def _hex(abgr: int) -> str:
    red, green, blue = (abgr >> shift & 0xFF for shift in (0, 8, 16))
    return f"#{red:02x}{green:02x}{blue:02x}"
