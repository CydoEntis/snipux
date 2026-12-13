"""Capturing on KDE Plasma through KWin's own screenshot service,
`org.kde.KWin.ScreenShot2`.

One `CaptureWorkspace` call is the whole virtual desktop in one shot, which
is the architectural rule exactly. KWin answers with the image's size and
format, and writes its raw pixels into a pipe whose writing end went with
the call.

KWin 6.0 to 6.7 answer only a program whose desktop entry asks for it -- see
`setup_desktop.kde.screenshot_entry` for how KWin tells who is calling; 6.8
dropped that check. A refusal is not the end: the backend is told once
(`on_denied`), so that entry can be written for the program that is running,
and asks again. If KWin still refuses, the portal behind it in the registry
takes the snip.
"""

from __future__ import annotations

import os
import threading
from typing import Callable

from PySide6.QtGui import QImage

from snipux import dbus, log

from . import screens
from .frame import Frame
from .registry import CaptureBackend
from .session import detect_session_type, on_kde_plasma

# KWin answers the call first and then writes the pixels from a thread of its
# own; a desktop of three 4K screens is ~100MB, so this is generous.
_READ_TIMEOUT_S = 10.0
_CALL_TIMEOUT_S = 10.0


_FORMATS_EVERY_BACKEND_GIVES = (
    QImage.Format.Format_RGB32,
    QImage.Format.Format_ARGB32,
    QImage.Format.Format_ARGB32_Premultiplied,
)


class KWinRefused(RuntimeError):
    """KWin said no: the caller is not one it lets take screenshots."""


def _image_from(results: dict, data: bytes) -> QImage:
    """The raw pixels KWin wrote, read as the image its answer describes."""
    def value(key):
        return results[key][1]

    if value("type") != "raw":
        raise RuntimeError(f"kwin: unexpected image type {value('type')!r}")
    width, height, stride = int(value("width")), int(value("height")), int(value("stride"))
    if len(data) < stride * height:
        raise RuntimeError(f"kwin: {len(data)} bytes of pixels, {stride * height} expected")
    image = QImage(data, width, height, stride, QImage.Format(int(value("format"))))
    if image.format() in _FORMATS_EVERY_BACKEND_GIVES:
        # A copy, so the image owns its pixels rather than borrowing `data`'s.
        return image.copy()
    # KWin 6.8 sends RGBX8888, and newer ones whatever the screen's buffer
    # is. Converted, so nothing downstream meets a format no other backend
    # hands it; the conversion makes the copy too.
    return image.convertToFormat(QImage.Format.Format_RGB32)


class _PipeReader:
    """Reads the pipe to its end on a thread, while the call is waited on:
    KWin may write before or after it answers, and a pipe holds only 64KB."""

    def __init__(self, fd: int):
        self._fd = fd
        self._chunks: list[bytes] = []
        self._thread = threading.Thread(target=self._read, name="snipux-kwin-pipe", daemon=True)
        self._thread.start()

    def _read(self) -> None:
        try:
            while chunk := os.read(self._fd, 1 << 20):
                self._chunks.append(chunk)
        except OSError:
            pass

    def data(self) -> bytes:
        self._thread.join(_READ_TIMEOUT_S)
        if self._thread.is_alive():
            raise RuntimeError("kwin: the screenshot's pixels did not arrive in time")
        return b"".join(self._chunks)

    def close(self) -> None:
        # The reader first, once KWin's end is closed too: an fd closed
        # under a thread still reading it could be some other file by the
        # time it reads again.
        self._thread.join(_READ_TIMEOUT_S)
        os.close(self._fd)


class KWinScreenShotBackend(CaptureBackend):
    """First on Plasma's Wayland session: one `CaptureWorkspace` call."""

    _BUS_NAME = "org.kde.KWin.ScreenShot2"
    _OBJECT_PATH = "/org/kde/KWin/ScreenShot2"
    _INTERFACE = "org.kde.KWin.ScreenShot2"
    _OPTIONS = {
        # At the densest screen's scale, so a 150% screen keeps its detail.
        # Without it KWin hands back the logical size, at scale 1.
        "native-resolution": ("b", True),
        "include-cursor": ("b", False),
        # KWin 6.6 and later leave the caller's own windows out unless told
        # not to. Every other route takes Snipux's editor or pin with the
        # rest of the desktop, so this one does too. Older KWins ignore it.
        "hide-caller-windows": ("b", False),
    }

    def __init__(self, on_denied: Callable[[], bool] | None = None):
        # Told when KWin refuses; True when it changed something worth
        # asking again for.
        self._on_denied = on_denied
        self._told_why = False

    def name(self) -> str:
        return "kwin-screenshot"

    def is_available(self) -> bool:
        return self.unavailable_reason() is None

    def unavailable_reason(self) -> str | None:
        if detect_session_type() != "wayland":
            return "not a Wayland session"
        if not on_kde_plasma():
            return "not a KDE Plasma session"
        return None

    def is_unnoticed(self) -> bool:
        # A D-Bus call and a pipe: no dialog, no flash and no sound. KWin
        # draws nothing for it; Spectacle's flash is Spectacle's own.
        return True

    def needs_ui_thread(self) -> bool:
        return False

    def capture(self) -> Frame:
        virtual_rect = screens.virtual_desktop_geometry()
        try:
            image = self._grab()
        except KWinRefused as refusal:
            if self._on_denied is None or not self._on_denied():
                self._say_why(refusal)
                raise
            image = self._grab()
        return Frame(
            image=image,
            logical_origin=virtual_rect.topLeft(),
            logical_size=virtual_rect.size(),
        )

    def _say_why(self, refusal: KWinRefused) -> None:
        """Once a run: every snip falls through to the portal, and the log
        would otherwise say the same thing at each one."""
        if self._told_why:
            return
        self._told_why = True
        log.note(
            f"Note: KWin refused Snipux's screenshot ({refusal}), so snips go "
            "through the screenshot portal instead. Run `snipux --setup` and "
            "try again; docs/design/kde.md says what KWin looks for."
        )

    def _grab(self) -> QImage:
        read_end, write_end = os.pipe()
        reader = _PipeReader(read_end)
        try:
            try:
                results = self._call(write_end)
            finally:
                # KWin holds its own copy now; ours closed is what lets the
                # reader see the end of the pixels.
                os.close(write_end)
            return _image_from(results, reader.data())
        finally:
            reader.close()

    def _call(self, write_end: int) -> dict:
        jeepney = dbus.jeepney()
        address = jeepney.DBusAddress(
            self._OBJECT_PATH, bus_name=self._BUS_NAME, interface=self._INTERFACE
        )
        message = jeepney.new_method_call(
            address, "CaptureWorkspace", "a{sv}h", (dict(self._OPTIONS), write_end)
        )
        connection = dbus.open_dbus_connection(bus="SESSION", enable_fds=True)
        try:
            reply = connection.send_and_get_reply(message, timeout=_CALL_TIMEOUT_S)
        finally:
            connection.close()
        if reply.header.message_type is jeepney.MessageType.error:
            raise _error_from(reply)
        return reply.body[0]


def _error_from(reply) -> Exception:
    """A refusal as `KWinRefused`, anything else as what KWin said."""
    error_name = str(reply.header.fields.get(_error_name_field(), ""))
    said = reply.body[0] if reply.body else error_name or "unspecified D-Bus error"
    if "NoAuthorized" in error_name or "AccessDenied" in error_name:
        return KWinRefused(said)
    return RuntimeError(f"kwin: {said}")


def _error_name_field():
    return dbus.jeepney().HeaderFields.error_name
