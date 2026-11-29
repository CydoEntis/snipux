"""GNOME Shell's screencast, over D-Bus."""

from __future__ import annotations

import posixpath

from PyQt6.QtCore import QRectF

from snipux import dbus

from ..options import RecordingOptions

# How long GNOME Shell is waited for. A Shell that has hung answers nothing,
# ever, and a D-Bus call without a limit waits with it -- the probe and
# pause() on the UI thread. Starting takes it ~500ms and stopping no more
# than the last frames take to write.
_PROBE_TIMEOUT_S = 2.0
_START_TIMEOUT_S = 15.0


class ShellScreencast:
    """`org.gnome.Shell.Screencast`, by manual D-Bus calls over jeepney: one
    screencast at a time, on the connection that started it.

    Three facts about Shell's own behaviour drive the shape of this class.
    All three were measured against a live GNOME Shell 46 session; every
    one of them contradicts what this file previously assumed, and each
    alone was enough to stop a recording from ever working:

    * **The recording dies with the D-Bus connection that started it.**
      Shell keys the in-progress screencast to the calling connection, so
      closing it once `ScreencastArea` returns leaves a truncated,
      duration-less file (measured: frozen at 4029 bytes, `duration=N/A`)
      and makes a later `StopScreencast()` from a fresh connection answer
      `False`. `_connection` is therefore opened by `start()` and held
      until `stop()`. Do not "tidy" this back into the open-call-close
      shape `GnomeShellHelperBackend.capture()` uses: that shape is right
      for a one-shot call and fatal for a stateful one.

    * **Shell chooses the container, and so the file extension.** It
      appends `.webm` to any path not already ending that way, so the file
      that appears is not the file that was asked for. `start()` returns
      the `filename_used` Shell reports instead of rejecting it.

    * **The interface moved.** GNOME 41 split Screencast out of the main
      shell object into a service of its own; Shell 46 answers only at the
      new address and returns "No such interface" at the old one.
    """

    # (bus name, object path), current layout first, legacy second -- see
    # the class docstring. Tried in order rather than either being assumed,
    # the same collect-and-report habit CLAUDE.md asks of capture backends.
    _ADDRESSES = (
        ("org.gnome.Shell.Screencast", "/org/gnome/Shell/Screencast"),
        ("org.gnome.Shell", "/org/gnome/Shell"),
    )
    _INTERFACE = "org.gnome.Shell.Screencast"
    _PROPERTIES_INTERFACE = "org.freedesktop.DBus.Properties"

    def __init__(self):
        # The live recording's lifeline, held from start() to stop() -- see
        # the class docstring for why closing it early truncates the file.
        self._connection = None
        # Which of `_ADDRESSES` answered, remembered by the availability
        # probe so start()/stop() address the same object without probing
        # again -- and so both halves of one recording are guaranteed to
        # talk to the same one.
        self._address = None
        # Set once Shell has said the recording is over without being asked.
        self._ended = False

    @property
    def is_recording(self) -> bool:
        """Whether a screencast was started and not yet stopped."""
        return self._connection is not None

    def _address_or_default(self) -> tuple[str, str]:
        """The address the availability probe settled on, or the current
        layout if nothing has probed yet.

        `start()` deliberately does not probe on its own: a probe costs a
        `Properties.Get` round trip, and `RecorderRegistry.start()` has
        always called `available()` (and so `is_available()`) immediately
        beforehand, which is what fills `_address` in.
        """
        return self._address or self._ADDRESSES[0]

    def supported(self) -> bool | str:
        """True if `ScreencastSupported` is set at one of `_ADDRESSES`,
        otherwise a reason string naming what each address answered.

        Unlike `GnomeShellHelperBackend.is_available()`'s cheap
        `XDG_SESSION_TYPE` guess, this makes real `Properties.Get` round
        trips -- a Wayland-but-not-GNOME session would sail past a
        session-type gate and only fail once `start()` was already
        attempted, and the acceptance criterion is specifically about
        `org.gnome.Shell.Screencast`'s own availability, not the session
        type. `RecorderRegistry.start()` calls this once per attempt, not
        in a hot loop, so the round trip is worth paying for a real answer
        instead of a guess -- do not "fix" this back to an env-var check.

        Folds "why not" into the return value rather than a bare bool
        because a failure has several distinct shapes (connection refused,
        no such interface, no such property, a malformed reply) worth
        naming individually rather than collapsing into one message.
        """
        try:
            connection = dbus.open_dbus_connection(bus="SESSION")
        except Exception as exc:  # noqa: BLE001 - reported, not swallowed
            return f"{type(exc).__name__}: {exc}"
        reasons = []
        try:
            for bus_name, object_path in self._ADDRESSES:
                outcome = self._query_supported(connection, bus_name, object_path)
                if outcome is True:
                    self._address = (bus_name, object_path)
                    return True
                reasons.append(f"{object_path}: {outcome}")
        finally:
            connection.close()
        return "; ".join(reasons)

    def _query_supported(self, connection, bus_name: str, object_path: str) -> bool | str:
        """Ask one address whether screencasting is supported."""
        try:
            properties = dbus.jeepney().DBusAddress(
                object_path,
                bus_name=bus_name,
                interface=self._PROPERTIES_INTERFACE,
            )
            message = dbus.jeepney().new_method_call(
                properties, "Get", "ss", (self._INTERFACE, "ScreencastSupported")
            )
            reply = connection.send_and_get_reply(message, timeout=_PROBE_TIMEOUT_S)
            error = _reply_error(reply)
            if error is not None:
                return error
            # A Properties.Get reply's body is a single variant, which
            # jeepney's low-level API represents as a (signature, value)
            # pair -- not a bare bool -- so this must unwrap one level
            # further than a plain method reply would.
            (variant,) = reply.body
            _signature, supported = variant
        except Exception as exc:  # noqa: BLE001 - reported, not swallowed
            return f"{type(exc).__name__}: {exc}"
        if not supported:
            return "org.gnome.Shell.Screencast reports ScreencastSupported=False"
        return True

    def start(self, rect: QRectF | None, path: str, options: RecordingOptions) -> str:
        """Start a screencast of `rect` -- or the whole virtual desktop, when
        it is None -- and return the file Shell is writing.

        The connection opened here stays open -- it is what keeps the
        recording alive -- and is closed by `stop()`, or immediately if
        starting fails, so a failed start leaks neither a socket nor a
        half-started server-side recording.
        """
        bus_name, object_path = self._address_or_default()
        connection = dbus.open_dbus_connection(bus="SESSION")
        try:
            self._watch_for_the_end(connection, bus_name)
            shell = dbus.jeepney().DBusAddress(
                object_path, bus_name=bus_name, interface=self._INTERFACE
            )
            if rect is None:
                reply = _call_screencast(connection, shell, path, options)
            else:
                reply = _call_screencast_area(connection, shell, rect, path, options)
            written = _written_path(reply, path)
        except Exception:
            # A call that timed out included: whatever it was going to
            # start, Shell ends when the connection that asked goes.
            connection.close()
            raise
        self._ended = False
        self._connection = connection
        return written

    def _watch_for_the_end(self, connection, bus_name: str) -> None:
        """Ask the bus to tell this connection if the recording ends by
        itself: Shell's `Error` signal, or Shell's recorder going away.

        Sent without waiting for an answer. A Shell too old to have the
        signal, or a bus that refuses, only leaves things as they were.
        """
        rules = (
            f"type='signal',interface='{self._INTERFACE}',member='Error'",
            "type='signal',sender='org.freedesktop.DBus',"
            f"member='NameOwnerChanged',arg0='{bus_name}'",
        )
        for rule in rules:
            connection.send(dbus.jeepney().message_bus.AddMatch(rule))

    def still_running(self) -> bool:
        """Reads what the bus has already delivered, and never waits."""
        connection = self._connection
        if connection is None:
            # Not started, or paused between pieces.
            return True
        try:
            # Bounded: anything else on the connection is a handful of
            # replies nobody is waiting for.
            for _ in range(20):
                if self._ended:
                    break
                self._ended = self._says_it_ended(connection.receive(timeout=0))
        except TimeoutError:
            pass
        except (OSError, EOFError, ConnectionError):
            # The bus itself went, and the recording with it.
            self._ended = True
        return not self._ended

    def _says_it_ended(self, message) -> bool:
        jeepney = dbus.jeepney()
        if message.header.message_type is not jeepney.MessageType.signal:
            return False
        member = message.header.fields.get(jeepney.HeaderFields.member)
        if member == "Error":
            return True
        if member != "NameOwnerChanged":
            return False
        name, old, new = message.body
        # An owner appearing is the recorder being started by our own call.
        return name == self._address_or_default()[0] and bool(old) and old != new

    def stop(self, timeout: float) -> None:
        """End the screencast via `StopScreencast()`, on the very connection
        `start()` opened.

        Reusing that connection is load-bearing, not tidiness: Shell keys
        the in-progress recording to the calling connection, and a
        `StopScreencast()` from any other one answers `False` while leaving
        the real recording running (measured on Shell 46). The connection
        is closed here whatever happens, since the recording is over either
        way and a held-open socket would otherwise outlive it.
        """
        connection = self._connection
        bus_name, object_path = self._address_or_default()
        try:
            shell = dbus.jeepney().DBusAddress(
                object_path, bus_name=bus_name, interface=self._INTERFACE
            )
            reply = connection.send_and_get_reply(
                dbus.jeepney().new_method_call(shell, "StopScreencast"),
                timeout=timeout,
            )
        except TimeoutError as exc:
            raise RuntimeError(
                "gnome-screencast: GNOME Shell did not answer StopScreencast()"
            ) from exc
        finally:
            connection.close()
            self._connection = None

        error = _reply_error(reply)
        if error is not None:
            raise RuntimeError(f"gnome-screencast: StopScreencast() failed: {error}")
        (success,) = reply.body
        if not success:
            raise RuntimeError("gnome-screencast: StopScreencast() reported failure")


def _reply_error(reply) -> str | None:
    """The D-Bus error text carried by `reply`, or None if `reply` is
    not an error.

    jeepney's blocking API *returns* an error message rather than
    raising it, and an error body is a bare `(message,)` -- the same
    arity a `Properties.Get` reply has. Unpacking one as the other is
    how "No such interface" surfaced as `ValueError: too many values
    to unpack (expected 2)`, discarding the one sentence that said
    what was actually wrong.
    """
    if getattr(reply.header, "message_type", None) is not dbus.jeepney().MessageType.error:
        return None
    body = getattr(reply, "body", None) or ()
    return str(body[0]) if body else "unspecified D-Bus error"


def _screencast_options(options: RecordingOptions) -> dict:
    """The `a{sv}` options dict shared by `ScreencastArea` and
    `Screencast`, from this recording's `options` -- which the caller
    sets at each start, so a Settings change takes effect on the next
    recording, and which every piece of a paused one then shares.

    jeepney's low-level API wants each `a{sv}` entry as its own
    `(dbus-signature, value)` pair, not a bare value. `draw-cursor` is
    Shell's boolean option for whether the cursor is composited into
    the recording, `framerate` its integer frames-per-second request.
    Both spellings are confirmed accepted by a live GNOME Shell 46
    session, which recorded real-time video with them (5.05s of wall
    clock producing a 5028ms file).
    """
    return {
        "draw-cursor": ("b", options.draw_cursor),
        "framerate": ("i", options.frame_rate),
    }


def _call_screencast_area(connection, shell, rect: QRectF, path: str, options: RecordingOptions):
    """Issue `ScreencastArea(iiiisa{sv})` for `rect` and return the reply."""
    # Round left/top/right/bottom independently and take the
    # difference for width/height, not independently-rounded
    # width/height, so adjacent regions stay pixel-aligned -- same
    # reasoning as Frame.crop() in capture.py.
    left = round(rect.left())
    top = round(rect.top())
    right = round(rect.left() + rect.width())
    bottom = round(rect.top() + rect.height())

    message = dbus.jeepney().new_method_call(
        shell,
        "ScreencastArea",
        "iiiisa{sv}",
        (
            left,
            top,
            right - left,
            bottom - top,
            path,
            _screencast_options(options),
        ),
    )
    return connection.send_and_get_reply(message, timeout=_START_TIMEOUT_S)


def _call_screencast(connection, shell, path: str, options: RecordingOptions):
    """Issue whole-desktop `Screencast(sa{sv})` and return the reply."""
    message = dbus.jeepney().new_method_call(
        shell,
        "Screencast",
        "sa{sv}",
        (
            path,
            _screencast_options(options),
        ),
    )
    return connection.send_and_get_reply(message, timeout=_START_TIMEOUT_S)


def _written_path(reply, path: str) -> str:
    """Shared success/filename handling for both `start()` calls;
    returns the filename Shell says it is writing.

    That filename is authoritative and routinely *not* `path` -- Shell
    appends `.webm` to anything not already named that way. This check
    used to reject any mismatch, which meant every real GNOME
    recording failed here *after* Shell had already started one,
    orphaning both the server-side recording and the file. A
    non-absolute answer is still refused, for the reason `start()`
    gives -- asked of `posixpath`, not `os.path`, because the answer
    comes from GNOME Shell and is always a POSIX path whatever
    interpreter reads it. `os.path.isabs()` is `ntpath.isabs()` on a
    Windows dev box, which since Python 3.13 calls a drive-less
    `/tmp/out.webm` *not* absolute -- enough to fail this backend's
    tests there while they pass on the Linux box that actually runs it.
    """
    error = _reply_error(reply)
    if error is not None:
        raise RuntimeError(f"gnome-screencast: {error}")
    success, filename = reply.body
    if not success:
        raise RuntimeError("gnome-screencast: recording start reported failure")
    if not filename or not posixpath.isabs(str(filename)):
        raise RuntimeError(
            f"gnome-screencast: reported a non-absolute recording path "
            f"{filename!r} for the requested {path!r}"
        )
    return str(filename)
