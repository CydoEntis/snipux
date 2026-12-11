"""Desktop notifications with a picture and buttons, and hearing which was
pressed.

Each one has a thread and a bus connection of its own, from sending it until
it is clicked or closed. The connection has to be the one that sent it: GNOME
signals what was clicked to the sender alone.
"""

from __future__ import annotations

import os
import socket
from typing import Callable

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage

from snipux import dbus, log, worker
from snipux.platform.base import ActionNotification

_INTERFACE = "org.freedesktop.Notifications"
_PATH = "/org/freedesktop/Notifications"
_CALL_TIMEOUT_S = 2.0

# More than any notification draws one.
_PICTURE_PX = 256

# How many are listened to at once. A daemon may keep one for hours without
# saying it closed, and each holds a thread and perhaps a whole snip.
_MOST_OPEN = 5

# Oldest first. Only the UI thread touches it.
_open: list[_Sent] = []


class _Sent(QObject):
    """One notification: `run` is its thread, the rest is the UI thread's."""

    _chosen = Signal(str)
    _failed = Signal()
    _over = Signal()

    def __init__(
        self,
        notification: ActionNotification,
        on_action: Callable[[str], None],
        on_failed: Callable[[], None],
    ):
        super().__init__()
        self._title, self._body = notification.title, notification.body
        self._actions = [text for action in notification.actions for text in action]
        self._picture = _image_data(notification.picture)
        self._on_action, self._on_failed = on_action, on_failed
        self._connection = None
        self._stopped = False
        queued = Qt.ConnectionType.QueuedConnection
        self._chosen.connect(self._act, queued)
        self._failed.connect(self._fail, queued)
        self._over.connect(self._forget, queued)

    def run(self) -> None:
        shown = False
        try:
            with dbus.open_dbus_connection() as connection:
                self._connection = connection
                sent_id, listens = self._send(connection)
                shown = True
                key = self._wait(connection, sent_id) if listens else None
                if key is not None:
                    self._chosen.emit(key)
        except Exception as exc:  # noqa: BLE001 - a notification is never worth a crash
            if not shown and not self._stopped:
                log.note(f"{self._title}: {self._body} (not shown: {exc})")
                self._failed.emit()
        finally:
            self._over.emit()

    def stop(self) -> None:
        """Stop listening, and let go of what the buttons would have used."""
        self._stopped = True
        self._on_action = self._on_failed = None
        if self._connection is None:
            return
        try:
            # What wakes a thread waiting on it.
            self._connection.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass  # Already closed.

    def _send(self, connection) -> tuple[int, bool]:
        """The notification's id, and whether there is anything to wait for."""
        # Imported here for the reason `dbus` gives.
        import html

        from jeepney.bus_messages import MatchRule, message_bus

        listens = "actions" in _call(connection, "GetCapabilities")[0]
        if listens:
            rule = MatchRule(type="signal", interface=_INTERFACE, path=_PATH)
            connection.send_and_get_reply(message_bus.AddMatch(rule), timeout=_CALL_TIMEOUT_S)
        body = (
            "Snipux", 0, "snipux", self._title, html.escape(self._body, quote=False),
            self._actions if listens else [],
            {"image-data": ("(iiibiiay)", self._picture)}, -1,
        )
        return _call(connection, "Notify", "susssasa{sv}i", body)[0], listens

    def _wait(self, connection, sent_id: int) -> str | None:
        """The key of what was clicked, or None once it closes without."""
        from jeepney import HeaderFields

        while not self._stopped:
            message = connection.receive()
            fields = message.header.fields
            if fields.get(HeaderFields.interface) != _INTERFACE:
                continue
            if message.body[0] != sent_id:
                continue
            if fields.get(HeaderFields.member) == "ActionInvoked":
                return message.body[1]
            if fields.get(HeaderFields.member) == "NotificationClosed":
                break
        return None

    def _act(self, key: str) -> None:
        if self._on_action is not None:
            self._on_action(key)

    def _fail(self) -> None:
        if self._on_failed is not None:
            self._on_failed()

    def _forget(self) -> None:
        self._on_action = self._on_failed = None
        if self in _open:
            _open.remove(self)


def _call(connection, method: str, signature: str | None = None, body: tuple = ()) -> tuple:
    """One call to the notification server, raising if it answers with an error."""
    from jeepney import DBusAddress, new_method_call
    from jeepney.wrappers import unwrap_msg

    server = DBusAddress(_PATH, bus_name=_INTERFACE, interface=_INTERFACE)
    message = new_method_call(server, method, signature, body)
    return unwrap_msg(connection.send_and_get_reply(message, timeout=_CALL_TIMEOUT_S))


def _image_data(picture: QImage) -> tuple:
    """`picture`, scaled down, as the `image-data` hint wants it: width,
    height, bytes per row, has alpha, bits per sample, channels, pixels."""
    if max(picture.width(), picture.height()) > _PICTURE_PX:
        picture = picture.scaled(
            _PICTURE_PX, _PICTURE_PX,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    rgba = picture.convertToFormat(QImage.Format.Format_RGBA8888)
    return (
        rgba.width(), rgba.height(), rgba.bytesPerLine(), True, 8, 4, bytes(rgba.constBits())
    )


def show(
    notification: ActionNotification,
    on_action: Callable[[str], None],
    on_failed: Callable[[], None],
) -> bool:
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return False
    sent = _Sent(notification, on_action, on_failed)
    _open.append(sent)
    while len(_open) > _MOST_OPEN:
        _open.pop(0).stop()
    worker.start_thread(sent, sent.run, "snipux-notify-actions")
    return True
