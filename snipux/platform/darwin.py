"""The macOS `Platform`: not implemented yet.

Windows gets full parity first (SNX-85); macOS is later. Every
desktop-integration operation here raises `UnimplementedPlatformError`
naming itself and "macOS", rather than silently doing nothing or pretending
Linux's `.desktop`/gsettings mechanism means anything here. Filling this in
for real means giving each method a macOS-native implementation (a `.app`
bundle/Login Item in place of a `.desktop`/autostart file, a system-level
hotkey registration in place of a GNOME custom keybinding, `~/Pictures` --
macOS's own, not Linux's XDG one -- in place of `~/Pictures` via
`XDG_DATA_HOME`) -- against exactly the interface
`snipux/platform/__init__.py` defines, with no other module needing to
change.

`build_capture_registry()` (SNX-86) does not raise, unlike the rest of this
class -- see `Platform.build_capture_registry()` for why: `--list-backends` and
`app.build_default_registry()` both need a real, always-answering registry,
not an exception. It answers with a registry containing one
`capture.UnsupportedPlatformBackend`, naming this platform. No real backend
is constructed here -- that is later work, not this ticket's.

`build_recording_registry()` (SNX-119) is not an exception the way
`build_capture_registry()` is: it raises `UnimplementedPlatformError`
naming itself and the operation, same as every other method above.
Recording has no `--list-backends`-style caller yet that needs a real,
always-answering registry, and `recording` has no
`UnsupportedPlatformBackend` of its own to hand back one that says so --
see `Platform.build_recording_registry()`'s own docstring.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from snipux import capture

from .base import Platform, UnimplementedPlatformError

# Type-only, like `RecorderRegistry`: the capture package imports this one at
# its top, so a name imported out of it here could still be undefined.
if TYPE_CHECKING:
    from snipux.setup_desktop import ShortcutAction
    from snipux.capture import BackendRegistry
    from snipux.recording import RecorderRegistry

_PLATFORM_NAME = "macOS"


class DarwinPlatform(Platform):
    def install_desktop_integration(
        self,
        *,
        shortcut: str | None = None,
        record_shortcut: str | None = None,
        history_shortcut: str | None = None,
    ) -> int:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "install_desktop_integration")

    def install_editor_integration(self) -> int:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "install_editor_integration")

    def remove_desktop_integration(self) -> int:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "remove_desktop_integration")

    def starts_at_login(self) -> bool:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "starts_at_login")

    def set_start_at_login(self, enabled: bool) -> bool:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "set_start_at_login")

    def bind_shortcut(self, shortcut: str | None = None) -> str:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "bind_shortcut")

    def unbind_shortcut(self) -> str:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "unbind_shortcut")

    def bind_record_shortcut(self, shortcut: str | None = None) -> str:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "bind_record_shortcut")

    def unbind_record_shortcut(self) -> str:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "unbind_record_shortcut")

    def holds_record_shortcut(self) -> bool:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "holds_record_shortcut")

    def bind_history_shortcut(self, shortcut: str | None = None) -> str:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "bind_history_shortcut")

    def unbind_history_shortcut(self) -> str:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "unbind_history_shortcut")

    def holds_history_shortcut(self) -> bool:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "holds_history_shortcut")

    def bind_tool_shortcut(
        self, action: ShortcutAction, shortcut: str | None = None
    ) -> str:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "bind_tool_shortcut")

    def unbind_tool_shortcut(self, action: ShortcutAction) -> str:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "unbind_tool_shortcut")

    def holds_tool_shortcut(self, action: ShortcutAction) -> bool:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "holds_tool_shortcut")

    def default_save_folder(self) -> Path:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "default_save_folder")

    def app_settings_folder(self) -> Path:
        # A fact about macOS rather than something to set up, so it can
        # answer before the rest of this class does.
        return Path.home() / "Library" / "Application Support"

    def build_capture_registry(self) -> BackendRegistry:
        registry = capture.BackendRegistry()
        registry.add(capture.UnsupportedPlatformBackend(_PLATFORM_NAME))
        return registry

    def build_recording_registry(self) -> "RecorderRegistry":
        raise UnimplementedPlatformError(_PLATFORM_NAME, "build_recording_registry")
