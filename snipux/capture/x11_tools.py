"""Capturing on X11 by running a screenshot tool: maim, import or scrot."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile

from PySide6.QtGui import QImage

from . import screens
from .frame import Frame
from .registry import CaptureBackend
from .session import detect_session_type


def _x11_shell_backend_available(binary: str) -> tuple[bool, str | None]:
    """Shared "am I usable" check for every shell-out X11 backend.

    Session type is checked before the binary so the reported reason is
    the more useful one when both would fail — e.g. on Wayland with `maim`
    installed, the reason should say "not an X11 session", not report a
    missing binary that isn't actually the blocker.
    """
    if detect_session_type() != "x11":
        return False, "not an X11 session"
    if shutil.which(binary) is None:
        return False, f"{binary} not found on PATH"
    return True, None


class _ShellOutX11Backend(CaptureBackend):
    """Shared plumbing for capture backends that shell out to a screenshot
    tool. Subclasses only supply a name, the binary to check for, and the
    argv that writes a capture to a given path.
    """

    def __init__(self, backend_name: str, binary: str):
        self._name = backend_name
        self._binary = binary

    def name(self) -> str:
        return self._name

    def is_available(self) -> bool:
        available, _reason = _x11_shell_backend_available(self._binary)
        return available

    def unavailable_reason(self) -> str | None:
        _available, reason = _x11_shell_backend_available(self._binary)
        return reason

    def _command(self, path: str) -> list[str]:
        """The argv to run, writing the capture to `path`."""
        raise NotImplementedError

    def capture(self) -> Frame:
        # These tools capture in X-server pixel space and have no notion of
        # Qt's logical coordinate system, so the logical geometry to report
        # comes from Qt, not from the tool's own output.
        virtual_rect = screens.virtual_desktop_geometry()

        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        tmp.close()
        path = tmp.name
        try:
            # A missing binary here (rather than at is_available() time) is
            # a TOCTOU race, not a "can't happen" — it still raises and lets
            # BackendRegistry.capture() move on to the next backend.
            subprocess.run(self._command(path), check=True)
            image = QImage(path)
            if image.isNull():
                raise RuntimeError(f"{self._name}: produced an unreadable image")
        finally:
            os.remove(path)

        return Frame(
            image=image,
            logical_origin=virtual_rect.topLeft(),
            logical_size=virtual_rect.size(),
        )


class MaimBackend(_ShellOutX11Backend):
    """Second in priority order: a lightweight, X11-only screenshot tool."""

    def __init__(self):
        super().__init__("maim", "maim")

    def _command(self, path: str) -> list[str]:
        return ["maim", path]


class ImportBackend(_ShellOutX11Backend):
    """Third in priority order: ImageMagick's `import`."""

    def __init__(self):
        super().__init__("import", "import")

    def _command(self, path: str) -> list[str]:
        # -window root is what makes this non-interactive; plain `import`
        # waits for the user to click a target window/region.
        return ["import", "-window", "root", path]


class ScrotBackend(_ShellOutX11Backend):
    """Fourth in priority order: scrot."""

    def __init__(self):
        super().__init__("scrot", "scrot")

    def _command(self, path: str) -> list[str]:
        return ["scrot", path]
