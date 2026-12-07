"""Capturing on Wayland through xdg-desktop-portal."""

from __future__ import annotations

import os
import stat
import time
import uuid

from PySide6.QtCore import QUrl
from PySide6.QtGui import QImage

from snipux import dbus, log
from snipux.i18n import tr

from . import screens
from .frame import Frame
from .registry import CaptureBackend
from .session import detect_session_type


class PortalScreenshotBackend(CaptureBackend):
    """Second in priority order: xdg-desktop-portal's Screenshot method,
    over the session bus via jeepney.

    The portal's request/response handshake has a documented failure mode:
    if the client sends the `Screenshot` call and only afterwards starts
    listening for the `Request` object's `Response` signal, a fast-replying
    portal's response can arrive in the gap and be missed forever. Avoiding
    that is the entire reason `capture()` below computes the request path
    and subscribes to it (`_subscribe`) *before* sending the request
    (`_send_request`), rather than the more obvious "call, then wait for
    reply" shape.
    """

    _BUS_NAME = "org.freedesktop.portal.Desktop"
    _OBJECT_PATH = "/org/freedesktop/portal/desktop"
    _INTERFACE = "org.freedesktop.portal.Screenshot"
    _REQUEST_INTERFACE = "org.freedesktop.portal.Request"
    _RESPONSE_TIMEOUT_SECONDS = 30

    def name(self) -> str:
        return "portal"

    def is_available(self) -> bool:
        # No D-Bus round-trip here: opening a connection isn't free, and
        # is_available() is called by BackendRegistry.available() on every
        # capture() attempt across the whole registry, not just this one.
        return detect_session_type() == "wayland"

    def unavailable_reason(self) -> str | None:
        return None if self.is_available() else "not a Wayland session"

    def _new_handle_token(self) -> str:
        # Must be unique per request: reusing a token would collide with
        # the Request object path of an earlier, possibly still-pending
        # call from this same connection.
        return f"snipux_{uuid.uuid4().hex}"

    def _request_path(self, unique_name: str, handle_token: str) -> str:
        # Per the xdg-desktop-portal spec, the Request object path is
        # deterministic from the caller's unique bus name (':1.23' becomes
        # '1_23') and the handle_token passed in the call's options — known
        # before the call is sent, not extracted from its reply. That's
        # what makes subscribing-before-sending possible at all.
        sender = unique_name.lstrip(":").replace(".", "_")
        return f"/org/freedesktop/portal/desktop/request/{sender}/{handle_token}"

    def _subscribe(self, connection, request_path: str):
        """Start listening for `request_path`'s `Response` signal.

        Split out from `capture()` so a test can assert this runs strictly
        before `_send_request()` — the ordering the portal's documented
        failure mode depends on.
        """
        rule = dbus.jeepney().MatchRule(
            type="signal",
            interface=self._REQUEST_INTERFACE,
            member="Response",
            path=request_path,
        )
        return connection.filter(rule)

    def _send_request(self, connection, handle_token: str) -> None:
        """Send the `Screenshot` method call. Must run after `_subscribe`."""
        portal = dbus.jeepney().DBusAddress(
            self._OBJECT_PATH, bus_name=self._BUS_NAME, interface=self._INTERFACE
        )
        message = dbus.jeepney().new_method_call(
            portal,
            "Screenshot",
            "sa{sv}",
            (
                "",
                {
                    "handle_token": ("s", handle_token),
                    # A process the keybinding just spawned (see SNX-67) has
                    # no window yet, so it has no parent to hand the portal
                    # for a *modal* dialog — and with `modal` left at the
                    # spec's default of true, GNOME's portal backend refuses
                    # the request outright rather than show an unparented
                    # modal one, with no dialog ever appearing on screen. A
                    # long-lived resident instance can go on to open windows
                    # of its own, so it doesn't hit this; a freshly spawned
                    # one asking for its very first frame does. Asking for a
                    # non-modal dialog is what lets GNOME show it regardless
                    # of whether the caller has a window at all.
                    "modal": ("b", False),
                    # Explicit, not just relying on the spec default of
                    # false: we always want the whole frozen frame handed
                    # back untouched, never a picker that lets the user crop
                    # before we ever see pixels — that would bypass "select
                    # in our own overlay" from CLAUDE.md's one architectural
                    # rule.
                    "interactive": ("b", False),
                },
            ),
        )
        connection.send(message)

    def capture(self) -> Frame:
        virtual_rect = screens.virtual_desktop_geometry()

        connection = dbus.open_dbus_connection(bus="SESSION")
        try:
            # Wall time, the clock file times are in: anything older than
            # this was not made for this request.
            response, asked_at = self._ask(connection)
            image_path = self._screenshot_path(*response.body)
            image = QImage(image_path)
            if image.isNull():
                raise RuntimeError("portal: produced an unreadable image")
            self._delete_own_screenshot(image_path, asked_at)
        finally:
            connection.close()

        return Frame(
            image=image,
            logical_origin=virtual_rect.topLeft(),
            logical_size=virtual_rect.size(),
        )

    def _ask(self, connection):
        """Make the request and wait for its answer: the `Response` signal,
        and when the request was made."""
        handle_token = self._new_handle_token()
        request_path = self._request_path(connection.unique_name, handle_token)

        # Subscribe before sending — see the class docstring. This
        # ordering, not the D-Bus plumbing around it, is the point of
        # this backend.
        filter_handle = self._subscribe(connection, request_path)
        asked_at = time.time()
        try:
            self._send_request(connection, handle_token)
            response = connection.recv_until_filtered(
                filter_handle.queue, timeout=self._RESPONSE_TIMEOUT_SECONDS
            )
        finally:
            filter_handle.close()
        return response, asked_at

    @staticmethod
    def _screenshot_path(response_code: int, results: dict) -> str:
        """The file the portal wrote, or an error saying what to do next."""
        if response_code == 1:
            # The user was shown the permission/picker dialog and
            # dismissed it — retrying with the same action is exactly
            # the right next step, so say that rather than the generic
            # "did not succeed".
            raise RuntimeError("portal: " + tr(
                "screenshot request was cancelled — press the "
                "shortcut again and approve the permission prompt"
            ))
        if response_code != 0:
            # 2 is "other error", and on GNOME it is far more often a
            # refused or unanswered permission prompt than a missing
            # portal: xdg-desktop-portal asks once before an app's first
            # silent screenshot and gives up on the prompt after 25s
            # (measured, GNOME 46), answering 2 either way. Both causes
            # are named. `results` has no "uri" to read, so this must
            # raise here rather than letting a bare KeyError stand in.
            raise RuntimeError("portal: " + tr(
                "screenshot refused (response code {code}) "
                "— if GNOME asked whether Snipux may take screenshots, allow "
                "it and try again; otherwise check that xdg-desktop-portal and "
                "a backend such as xdg-desktop-portal-gnome are installed",
                code=response_code,
            ))
        return QUrl(results["uri"][1]).toLocalFile()

    # How much older than the request the portal's file may look and still
    # be its own: FAT and exFAT round file times to two seconds.
    _FILE_TIME_SLACK_SECONDS = 2.0

    @classmethod
    def _delete_own_screenshot(cls, path: str, asked_at: float) -> None:
        """Remove the file the portal wrote for the request made at
        `asked_at`, now that its pixels are held.

        The portal hands back a file and leaves it: GNOME's goes into the
        Pictures folder, so every snip left a full-desktop screenshot there
        that nobody asked for and nobody could have redacted. Only a plain
        file made for this request goes. Anything else -- a link, a folder,
        a picture that was already there -- is not ours, and a file that
        cannot be removed is no reason to lose the capture.
        """
        try:
            found = os.lstat(path)
            if (
                stat.S_ISREG(found.st_mode)
                and found.st_mtime >= asked_at - cls._FILE_TIME_SLACK_SECONDS
            ):
                os.remove(path)
        except (OSError, ValueError) as exc:
            log.note(f"Note: could not remove the portal's own screenshot: {exc}")
