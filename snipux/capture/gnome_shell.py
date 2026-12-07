"""Capturing on Wayland through GNOME Shell's own D-Bus screenshot method."""

from __future__ import annotations

import os
import tempfile

from PySide6.QtGui import QImage

from snipux import dbus

from . import screens
from .frame import Frame
from .registry import CaptureBackend
from .session import detect_session_type


class GnomeShellHelperBackend(CaptureBackend):
    """Third and last-resort fallback: GNOME Shell's own D-Bus screenshot
    method, `org.gnome.Shell.Screenshot`.

    Unlike the portal, this is a single synchronous method call with no
    request/response-signal handshake, so no subscribe-before-send concern
    applies here. Unlike the portal (which owns wherever it saves its
    screenshot and hands back a URI we merely read), we supply `filename`
    to this call ourselves — same as every `_ShellOutX11Backend` subclass
    creating its own tempfile before shelling out — so it gets the same
    tempfile/`finally`-cleanup treatment.
    """

    # (bus name, object path, interface): where Shell has answered
    # Screenshot, newest first. GNOME 41 gave it a bus name of its own and
    # started refusing any caller not on its allowlist -- measured on
    # GNOME 46: "AccessDenied: Screenshot is not allowed" there, and "No
    # such method" at the address this used to call. So on a current GNOME
    # this backend reports why it cannot help, and the portal is the route;
    # it still works where Shell is old enough to answer anyone.
    _ADDRESSES = (
        ("org.gnome.Shell.Screenshot", "/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot"),
        ("org.gnome.Shell", "/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot"),
    )

    def name(self) -> str:
        return "gnome-shell-helper"

    def is_available(self) -> bool:
        return self._availability() is None

    def unavailable_reason(self) -> str | None:
        return self._availability()

    def _availability(self) -> str | None:
        if detect_session_type() != "wayland":
            return "not a Wayland session"
        try:
            connection = dbus.open_dbus_connection(bus="SESSION")
        except Exception as exc:  # noqa: BLE001 - availability is reported
            return f"cannot reach the session bus: {type(exc).__name__}: {exc}"
        try:
            bus = dbus.jeepney().DBusAddress(
                "/org/freedesktop/DBus",
                bus_name="org.freedesktop.DBus",
                interface="org.freedesktop.DBus",
            )
            reply = connection.send_and_get_reply(
                dbus.jeepney().new_method_call(bus, "NameHasOwner", "s", ("org.gnome.Shell",))
            )
            if reply.header.message_type is dbus.jeepney().MessageType.error:
                body = reply.body or ("unspecified D-Bus error",)
                return f"cannot query GNOME Shell: {body[0]}"
            (owned,) = reply.body
            return None if owned else "GNOME Shell is not running on the session bus"
        except Exception as exc:  # noqa: BLE001 - availability is reported
            return f"cannot query GNOME Shell: {type(exc).__name__}: {exc}"
        finally:
            connection.close()

    def capture(self) -> Frame:
        virtual_rect = screens.virtual_desktop_geometry()

        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        tmp.close()
        path = tmp.name
        try:
            filename = self._screenshot(path)
            image = QImage(filename)
            if image.isNull():
                raise RuntimeError("gnome-shell-helper: produced an unreadable image")
        finally:
            os.remove(path)

        return Frame(
            image=image,
            logical_origin=virtual_rect.topLeft(),
            logical_size=virtual_rect.size(),
        )

    def _screenshot(self, path: str) -> str:
        """Ask each of `_ADDRESSES` in turn for a screenshot at `path`, and
        return the file Shell wrote; raise with every answer if none did.

        jeepney hands an error back as a reply rather than raising it, and
        an error's body is one string where a success is two values -- so it
        is checked for first. Unpacking one as the other is how "Screenshot
        is not allowed" surfaced as "not enough values to unpack".
        """
        answers = []
        connection = dbus.open_dbus_connection(bus="SESSION")
        try:
            for bus_name, object_path, interface in self._ADDRESSES:
                shell = dbus.jeepney().DBusAddress(object_path, bus_name=bus_name, interface=interface)
                reply = connection.send_and_get_reply(
                    dbus.jeepney().new_method_call(shell, "Screenshot", "bbs", (False, False, path))
                )
                if reply.header.message_type is dbus.jeepney().MessageType.error:
                    body = reply.body or ("unspecified D-Bus error",)
                    answers.append(f"{bus_name}: {body[0]}")
                    continue
                success, filename = reply.body
                if success:
                    return filename
                answers.append(f"{bus_name}: Screenshot() reported failure")
        finally:
            connection.close()
        raise RuntimeError("gnome-shell-helper: " + "; ".join(answers))
