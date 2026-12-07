"""What a capture backend is, and the registry that tries them in order.

Per CLAUDE.md's one architectural rule, the entire virtual desktop is
captured in a single shot and everything downstream (selection, cropping,
annotation) operates on that frozen frame rather than asking the compositor
for pixels again.
"""

from __future__ import annotations

import shutil
from abc import ABC, abstractmethod

from snipux import platform
from snipux.i18n import tr

from .frame import Frame
from .session import detect_session_type


class CaptureBackend(ABC):
    """A way of grabbing the virtual desktop on a particular session type."""

    @abstractmethod
    def name(self) -> str:
        """A short, human-readable identifier, e.g. 'grim' or 'qt-native'."""

    @abstractmethod
    def is_available(self) -> bool:
        """Whether this backend can plausibly run in the current session."""

    def unavailable_reason(self) -> str | None:
        """Why `is_available()` is False, or None if it is True.

        Kept as a separate accessor rather than folded into
        `is_available()` so `BackendRegistry.available()`'s filter stays a
        plain boolean check.
        """
        return None

    def is_unnoticed(self) -> bool:
        """Whether `capture` can be called several times a second and nobody
        would know: no dialog, flash or sound, and quick. What a scrolling
        screenshot needs; False until a backend says otherwise."""
        return False

    def needs_ui_thread(self) -> bool:
        """Whether `capture` may only be called on the UI thread."""
        return True

    @abstractmethod
    def capture(self) -> Frame:
        """Grab the entire virtual desktop in a single shot."""


def _missing_backend_advice() -> str:
    """A package to suggest installing, chosen for the detected session type.

    Session type is read fresh here (rather than threaded in from the
    caller) so `CaptureError` can compute its own message from just the
    failures list. Naming a session-specific package rather than every
    known backend's matters: telling a Wayland user to install maim (an
    X11-only tool) would send them chasing a fix that can't work for them.

    Checked first, before any of that Linux-only reasoning: on Windows
    "install grim/maim via apt" is not merely unhelpful, it's advice for a
    different OS entirely. `build_windows_registry()`'s own backends gate
    themselves with `is_available()`, so this only fires there if neither
    can even be tried -- still worth a platform-appropriate message rather
    than falling through to Linux's.
    """
    if platform.is_windows():
        return tr("check that this build of Snipux includes Windows capture support")
    if shutil.which("pacman"):
        install = "sudo pacman -S"
    elif shutil.which("apt-get"):
        install = "sudo apt install"
    elif shutil.which("dnf"):
        install = "sudo dnf install"
    else:
        # A command, not words: the package manager's own is unknown.
        install = "install"
    session_type = detect_session_type()
    if session_type == "wayland":
        return tr("install grim (e.g. `{command}`)", command=f"{install} grim")
    if session_type == "x11":
        return tr("install maim (e.g. `{command}`)", command=f"{install} maim")
    return tr(
        "install grim for Wayland or maim for X11 (e.g. `{command}`)",
        command=f"{install} grim maim",
    )


class CaptureError(Exception):
    """Raised by `BackendRegistry.capture()` when every backend fails.

    Carries every `(backend_name, exception)` pair collected along the way,
    not just the last one, so failures can be reported together per
    CLAUDE.md's "a capture backend that fails must not stop the next one"
    rule. `failures` is empty specifically when no backend was even
    available to try (a freshly installed machine with no capture tooling)
    — that case gets its own message rather than falling through to "all
    capture backends failed: " with nothing after the colon, since a
    fresh-install user is exactly who this message needs to be useful for.
    """

    def __init__(self, failures: list[tuple[str, Exception]]):
        self.failures = failures
        if not failures:
            super().__init__(
                tr("no capture backend is available: {advice}", advice=_missing_backend_advice())
            )
            return
        summary = "; ".join(f"{name}: {exc}" for name, exc in failures)
        super().__init__(tr("all capture backends failed: {summary}", summary=summary))


class BackendRegistry:
    """An ordered collection of `CaptureBackend`s, tried in order."""

    def __init__(self, backends: list[CaptureBackend] | None = None):
        self._backends = list(backends) if backends else []

    def __iter__(self):
        return iter(self._backends)

    def __len__(self) -> int:
        return len(self._backends)

    def add(self, backend: CaptureBackend) -> None:
        self._backends.append(backend)

    def available(self) -> list[CaptureBackend]:
        """Backends whose `is_available()` is True, in registration order."""
        return [b for b in self._backends if b.is_available()]

    def unnoticed(self) -> list[CaptureBackend]:
        """The available ones that can be asked over and over, in order."""
        return [b for b in self.available() if b.is_unnoticed()]

    def capture(self) -> Frame:
        """Try available backends in order; return the first successful Frame.

        A backend raising does not stop the next one from being tried. If
        every available backend fails, raises `CaptureError` carrying all
        collected failures.
        """
        failures: list[tuple[str, Exception]] = []
        for backend in self.available():
            try:
                return backend.capture()
            except Exception as exc:  # noqa: BLE001 - collected, not swallowed
                failures.append((backend.name(), exc))
        raise CaptureError(failures)


class UnsupportedPlatformBackend(CaptureBackend):
    """Placeholder registered by a platform whose `Platform.build_capture_registry()`
    (see `snipux/platform/__init__.py`) has no real backend implemented yet
    -- macOS today (SNX-88 gave Windows a real one).

    Always unavailable, so `BackendRegistry.capture()` never reaches
    `capture()` below -- CLAUDE.md's "no backend constructed on a platform
    it cannot run on" is about running one, and this is only ever named,
    never run. What it buys over the registry staying empty is that
    `unavailable_reason()` names the platform: `--list-backends` on Windows
    would otherwise print "no backends registered", which reads exactly
    like a bug rather than the honest, still-unimplemented state it is.
    """

    def __init__(self, platform_name: str):
        self._platform_name = platform_name

    def name(self) -> str:
        return f"{self._platform_name.lower()}-native"

    def is_available(self) -> bool:
        return False

    def unavailable_reason(self) -> str | None:
        return f"{self._platform_name} capture is not implemented yet"

    def capture(self) -> Frame:
        # Never reached in practice: is_available() is always False, so
        # BackendRegistry.capture() skips straight past this backend.
        # Raising plainly here (rather than pretending to succeed) is what
        # keeps that true if something ever calls capture() directly.
        raise NotImplementedError(self.unavailable_reason())
