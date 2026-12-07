"""The registry that tries recording backends in order.

Mirrors `capture`'s `CaptureBackend`/`BackendRegistry` pattern rather
than inventing a second one, per `docs/design/recording.md`'s ticket 1: try
backends in order, collect every failure, report them together, never let
one failure stop the next (CLAUDE.md's "a backend that fails must not stop
the next one" applies here too). Recording is stateful -- started and
stopped, not produced in one call -- so `start()`/`stop()` replace
`capture()`, but the try/collect/raise shape is unchanged.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF

from snipux import platform
from snipux.i18n import tr

from .backend import RecordingBackend
from .options import AUDIO_OFF, RecordingOptions


def _platform_name() -> str:
    """Human-readable platform name for `RecordingError`'s message.

    Deliberately not `capture`'s `_missing_backend_advice()` or
    `detect_session_type()`: that function's shape is Linux-package-advice
    specific ("install grim via apt"), and there is no such fix for
    recording on any platform yet -- this ticket adds no backend at all.
    Naming the platform is the honest thing `RecordingError` can say
    instead.
    """
    # Anything that is neither Windows nor macOS has always read as Linux
    # here; `os_name()` would name it by its raw `sys.platform` instead.
    name = platform.os_name()
    return name if name in ("Windows", "macOS") else "Linux"


class RecordingError(Exception):
    """Raised by `RecorderRegistry.start()` when every backend fails.

    Carries every `(backend_name, exception)` pair collected along the way,
    not just the last one, same as `CaptureError`, per CLAUDE.md's "a
    backend that fails must not stop the next one". `failures` is empty
    specifically when no backend was even available to try. Unlike
    `CaptureError`, that case cannot fall back to package-install advice --
    there is no such fix for recording yet -- so instead it names the
    platform and, given `unavailable` (name, reason) pairs from
    `RecorderRegistry.unavailable()`, enumerates every registered backend
    and why it couldn't be tried. With no backends registered at all (a
    bare, freshly-constructed registry -- this ticket's own end state),
    `unavailable` is itself empty and the message falls back to just the
    platform sentence, since there is nothing to enumerate.
    """

    def __init__(
        self,
        failures: "list[tuple[str, Exception]] | str",
        unavailable: list[tuple[str, str | None]] | None = None,
    ):
        if isinstance(failures, str):
            # `RecordingError("the display is locked")` is the obvious thing
            # to write, and a backend author will write it -- the Windows
            # and macOS recorders are the next ones to exist. Without this
            # the string is iterated as a list of (name, exception) pairs
            # and the *exception constructor* raises ValueError, burying
            # whatever actually went wrong.
            self.failures = []
            self.unavailable = unavailable or []
            super().__init__(failures)
            return

        self.failures = failures
        self.unavailable = unavailable or []
        if not failures:
            platform_name = _platform_name()
            if not self.unavailable:
                super().__init__(tr(
                    "no recording backend is available on {system}", system=platform_name
                ))
                return
            tried = "; ".join(f"{name}: {reason}" for name, reason in self.unavailable)
            super().__init__(tr(
                "no recording backend is available on {system} (tried: {tried})",
                system=platform_name, tried=tried,
            ))
            return
        summary = "; ".join(f"{name}: {exc}" for name, exc in failures)
        super().__init__(tr("all recording backends failed: {summary}", summary=summary))


class RecorderRegistry:
    """An ordered collection of `RecordingBackend`s, tried in order."""

    def __init__(self, backends: list[RecordingBackend] | None = None):
        self._backends = list(backends) if backends else []

    def __iter__(self):
        return iter(self._backends)

    def __len__(self) -> int:
        return len(self._backends)

    def add(self, backend: RecordingBackend) -> None:
        self._backends.append(backend)

    def available(self) -> list[RecordingBackend]:
        """Backends whose `is_available()` is True, in registration order."""
        return [b for b in self._backends if b.is_available()]

    def unavailable(self) -> list[tuple[str, str | None]]:
        """Name and `unavailable_reason()` for every registered backend
        *not* in `available()`, in registration order.

        `capture` has no equivalent of this -- `CaptureError` doesn't
        need one, since it falls back to session-type advice instead. This
        is what lets `RecordingError` report "which were tried and why"
        even when `available()` is empty and `start()`'s loop below never
        runs: without it, nothing in this module still knows about the
        unavailable backends by the time `RecordingError` is constructed.
        """
        return [(b.name(), b.unavailable_reason()) for b in self._backends if not b.is_available()]

    def start(
        self,
        rect: QRectF | None,
        path: str,
        audio_source: str = AUDIO_OFF,
        options: RecordingOptions | None = None,
    ) -> tuple[RecordingBackend, str]:
        """Try available backends in order; return the first that starts
        recording `rect` (or the whole virtual desktop, when `rect` is
        None) to `path` successfully.

        Unlike `BackendRegistry.capture()`, which hands back the value a
        backend produced, this hands back *which backend* started, paired
        with the path it is actually writing -- recording is stateful, so
        the caller needs the backend to call `.stop()` later, and the path
        because a backend may not have honoured the one it was given (see
        `RecordingBackend.start()`). Returning them together makes the
        second impossible to forget. A backend raising in `start()` does not stop the
        next one from being tried. If every available backend fails, raises
        `RecordingError` carrying all collected failures. Always passes
        `unavailable=self.unavailable()` too, so a caller catching
        `RecordingError` never has to call back into the registry to see
        which backends existed and why each was unavailable -- both are
        already on the exception, whether `failures` ended up empty or not.

        `options` is the caller's frame rate and cursor choice, read by it
        for each recording so a change in Settings takes effect on the next
        one. Left out, a backend keeps the options it already has.
        """
        failures: list[tuple[str, Exception]] = []
        for backend in self.available():
            try:
                backend.set_audio_source(audio_source)
                if options is not None:
                    backend.set_options(options)
                return backend, backend.start(rect, path)
            except Exception as exc:  # noqa: BLE001 - collected, not swallowed
                failures.append((backend.name(), exc))
        raise RecordingError(failures, unavailable=self.unavailable())
