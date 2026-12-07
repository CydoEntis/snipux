"""Grabbing one region of the live screen, again and again."""

from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage

from snipux.capture import BackendRegistry, CaptureError


class RegionGrabber:
    """Only through backends nobody notices: never the portal's dialog or
    flash, however the others fail. Backends are tried in order, and the one
    that worked goes first from then on."""

    def __init__(self, registry: BackendRegistry, region: QRectF):
        # Absolute logical coordinates; frames come out in physical pixels.
        self._region = QRectF(region)
        self._backends = registry.unnoticed()

    @property
    def is_possible(self) -> bool:
        return bool(self._backends)

    @property
    def needs_ui_thread(self) -> bool:
        return any(backend.needs_ui_thread() for backend in self._backends[:1])

    def grab(self) -> QImage:
        failures: list[tuple[str, Exception]] = []
        for backend in list(self._backends):
            if failures and backend.needs_ui_thread() != self.needs_ui_thread:
                # Being called on a thread this one cannot run on: next time.
                self._put_first(backend)
                break
            try:
                image = self._crop(backend)
            except Exception as exc:  # noqa: BLE001 - collected, not swallowed
                failures.append((backend.name(), exc))
                continue
            self._put_first(backend)
            return image
        raise CaptureError(failures)

    def _crop(self, backend) -> QImage:
        image = backend.capture().crop(self._region).image
        if image.isNull():
            raise RuntimeError("the region is not on any screen")
        return image

    def _put_first(self, backend) -> None:
        self._backends.remove(backend)
        self._backends.insert(0, backend)
