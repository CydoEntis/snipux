"""Capturing on Wayland with grim, the wlroots screenshot utility."""

from __future__ import annotations

import shutil
import subprocess
import threading

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QImage, QPainter

from . import screens
from .frame import Frame
from .registry import CaptureBackend
from .session import detect_session_type


# Long enough for a compositor under load; a grim that has not answered
# by then is not going to, and the single grab gets its turn.
_PER_OUTPUT_TIMEOUT_S = 5


def _wayland_shell_backend_available(binary: str) -> tuple[bool, str | None]:
    """Wayland counterpart of `_x11_shell_backend_available`.

    Kept as its own function rather than generalized across session types —
    Wayland's shell-out backend (grim) has different flags/output-selection
    needs than the X11 tools, and CLAUDE.md scopes platform differences to
    stay confined within this file, not necessarily into one shared helper.
    """
    if detect_session_type() != "wayland":
        return False, "not a Wayland session"
    if shutil.which(binary) is None:
        return False, f"{binary} not found on PATH"
    return True, None


class GrimBackend(CaptureBackend):
    """First in priority order: grim, the wlroots screenshot utility.

    Run with no `-o`/`-g` it stitches every output into one image, which is
    exactly the "whole virtual desktop in one shot" contract `Frame`
    expects — logical geometry still comes from `screens.virtual_desktop_geometry()`
    rather than grim's own output, since grim has no notion of Qt's logical
    coordinate space, same reason `_ShellOutX11Backend` does that.
    """

    def name(self) -> str:
        return "grim"

    def is_available(self) -> bool:
        available, _reason = _wayland_shell_backend_available("grim")
        return available

    def unavailable_reason(self) -> str | None:
        _available, reason = _wayland_shell_backend_available("grim")
        return reason

    def is_unnoticed(self) -> bool:
        return True

    def needs_ui_thread(self) -> bool:
        return False

    def __init__(self) -> None:
        # Screen layouts whose per-output grab did not come back usable, so
        # each one costs a failed attempt once rather than on every snip.
        self._per_output_refused: set[tuple] = set()

    def capture(self) -> Frame:
        virtual_rect = screens.virtual_desktop_geometry()

        image = self._capture_per_output(virtual_rect)
        if image is None:
            image = self._capture_whole_desktop()

        return Frame(
            image=image,
            logical_origin=virtual_rect.topLeft(),
            logical_size=virtual_rect.size(),
        )

    @staticmethod
    def _capture_whole_desktop() -> QImage:
        # Raw PPM straight down a pipe: this frame only lives long
        # enough to be decoded, so any compression or temp file is pure
        # delay. Measured on a 6400x1440 Omarchy desktop: grim writing a
        # level-0 PNG and Qt reading it back took ~117ms; PPM over stdout
        # took ~80ms, with identical pixels and no 37MB file written and
        # deleted per snip. Final user-facing saves still use
        # output.save_image's encoder.
        result = subprocess.run(
            ["grim", "-t", "ppm", "-"], check=True, capture_output=True
        )
        image = QImage.fromData(result.stdout, "PPM")
        if image.isNull():
            raise RuntimeError("grim: produced an unreadable image")
        return image

    def _capture_per_output(self, virtual_rect: QRectF) -> QImage | None:
        """Every output grabbed by its own grim, all at once, laid out into
        one virtual-desktop image (physical pixels) -- or None, and the
        caller takes the single grab.

        One grim for the whole desktop asks for each output in turn and
        then composites and writes them through one pipe: ~80-90ms for
        three monitors (6400x1440) on Omarchy. One grim per output, started
        together, took ~45ms for the same pixels, and laying them out here
        ~10ms more. It is still the one grab, up front, before any
        interaction: the outputs are requested within a millisecond of each
        other rather than in a single compositor request.

        Only where the outputs can be laid out without guessing: at least
        two screens, each with a name the compositor knows, and images whose
        size is the screen's logical size times one ratio shared by all of
        them. Anything else -- a mixed-scale desk, a name grim does not
        recognise, one failed process -- is refused for that layout and
        remembered, so it is not attempted again on the next snip.
        """
        outputs = screens.all_screens()
        names = [str(getattr(output, "name", lambda: "")() or "") for output in outputs]
        if len(outputs) < 2 or not all(names) or len(set(names)) != len(names):
            return None
        geometries = [QRectF(output.geometry()) for output in outputs]
        layout = tuple(
            (name, g.x(), g.y(), g.width(), g.height())
            for name, g in zip(names, geometries)
        )
        if layout in self._per_output_refused:
            return None

        composed = _lay_out(_grab_outputs(names), geometries, virtual_rect)
        if composed is None:
            self._per_output_refused.add(layout)
        return composed


def _grab_outputs(names: list[str]) -> "list[QImage | None]":
    """Each output grabbed by a grim of its own, all running at once. None
    in place of one that failed."""
    processes: list[subprocess.Popen] = []
    try:
        for name in names:
            processes.append(
                subprocess.Popen(
                    ["grim", "-t", "ppm", "-o", name, "-"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                )
            )
        return _read_all(processes)
    except OSError:
        return [None] * len(names)
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
                process.wait()


def _read_all(processes: list[subprocess.Popen]) -> "list[QImage | None]":
    """Every process's image, each pipe drained on its own thread: three
    6-11MB images do not fit in a pipe buffer, and reading them in turn
    would stall the other two grims mid-write."""
    images: list[QImage | None] = [None] * len(processes)

    def read(index: int) -> None:
        images[index] = _decoded_output(processes[index])

    readers = [
        threading.Thread(target=read, args=(index,), daemon=True)
        for index in range(len(processes))
    ]
    for reader in readers:
        reader.start()
    for reader in readers:
        reader.join()
    return images


def _decoded_output(process: subprocess.Popen) -> QImage | None:
    try:
        data, _ = process.communicate(timeout=_PER_OUTPUT_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError):
        return None
    if process.returncode != 0:
        return None
    decoded = QImage.fromData(data, "PPM")
    return None if decoded.isNull() else decoded


def _lay_out(
    images: "list[QImage | None]", geometries: list[QRectF], virtual_rect: QRectF
) -> QImage | None:
    """`images` (physical pixels, one per screen) placed at their
    screens' `geometries` (logical, absolute) inside one image covering
    `virtual_rect`. None unless every image is its screen's logical size
    times the same ratio."""
    if any(image is None for image in images) or not images:
        return None
    ratio = images[0].width() / geometries[0].width()
    for image, geometry in zip(images, geometries):
        if (
            abs(image.width() - geometry.width() * ratio) > 1
            or abs(image.height() - geometry.height() * ratio) > 1
        ):
            return None
    composed = QImage(
        round(virtual_rect.width() * ratio),
        round(virtual_rect.height() * ratio),
        QImage.Format.Format_RGB32,
    )
    # Black where no monitor is, as grim's own composite has it.
    composed.fill(0xFF000000)
    painter = QPainter(composed)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
    for image, geometry in zip(images, geometries):
        painter.drawImage(
            QPointF(
                round((geometry.x() - virtual_rect.x()) * ratio),
                round((geometry.y() - virtual_rect.y()) * ratio),
            ),
            image,
        )
    painter.end()
    return composed
