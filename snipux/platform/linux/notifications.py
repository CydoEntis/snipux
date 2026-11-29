"""Desktop notifications, over the session bus."""

from __future__ import annotations

import os
import threading

from snipux import dbus, log

_NOTIFY_TIMEOUT_S = 2.0


def _send_notification(title: str, message: str) -> None:
    """One `org.freedesktop.Notifications.Notify`. Runs on its own thread:
    a notification daemon that is missing, starting or stuck must not hold
    the UI up."""
    try:
        with dbus.open_dbus_connection() as connection:
            # Imported here for the reason `dbus` gives.
            import html

            from jeepney import DBusAddress, new_method_call

            interface = "org.freedesktop.Notifications"
            server = DBusAddress(
                "/org/freedesktop/Notifications", bus_name=interface, interface=interface
            )
            # Escaped: servers may read the body as markup, and it is often
            # a file name. 0 replaces nothing, -1 leaves how long to the
            # server.
            body = (
                "Snipux", 0, "snipux", title, html.escape(message, quote=False), [], {}, -1,
            )
            connection.send_and_get_reply(
                new_method_call(server, "Notify", "susssasa{sv}i", body),
                timeout=_NOTIFY_TIMEOUT_S,
            )
    except Exception as exc:  # noqa: BLE001 - a notification is never worth a crash
        log.note(f"{title}: {message} (not shown: {exc})")


def notify(title: str, message: str) -> bool:
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return False
    thread = threading.Thread(
        target=_send_notification, args=(title, message), name="snipux-notify"
    )
    thread.daemon = True
    thread.start()
    return True
