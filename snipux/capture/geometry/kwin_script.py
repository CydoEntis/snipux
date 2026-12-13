"""Running a few lines of JavaScript inside KWin and getting their answer.

KWin tells no client where other programs' windows are, but it runs scripts
it is handed over D-Bus (`org.kde.kwin.Scripting`), and a script may call
out over D-Bus itself (`callDBus`). So the script is written to a file,
loaded, run, and calls back to this process's own connection with one JSON
string, which is the answer. The same way kdotool asks KWin.
"""

from __future__ import annotations

import json
import os
import tempfile
import uuid

from snipux import dbus

_KWIN = "org.kde.KWin"
_SCRIPTING_PATH = "/Scripting"
_SCRIPTING_INTERFACE = "org.kde.kwin.Scripting"
_SCRIPT_INTERFACE = "org.kde.kwin.Script"
# Where the script calls back to, on this process's own connection.
ANSWER_PATH = "/org/snipux/KWin"
ANSWER_INTERFACE = "org.snipux.KWin"
ANSWER_MEMBER = "answer"
_TIMEOUT_S = 2.0


class KWinScriptError(RuntimeError):
    """KWin could not be asked, or did not answer."""


def answer_call(service: str, expression: str) -> str:
    """The JavaScript that sends `expression`, as JSON, back to `service`."""
    return (
        f"callDBus({json.dumps(service)}, {json.dumps(ANSWER_PATH)}, "
        f"{json.dumps(ANSWER_INTERFACE)}, {json.dumps(ANSWER_MEMBER)}, "
        f"JSON.stringify({expression}));"
    )


def run(body: str, answer: str):
    """Run `body` in KWin, then send back the value of the JavaScript
    expression `answer`; return it, decoded. Raises `KWinScriptError`."""
    connection = _connect()
    try:
        source = body + "\n" + answer_call(connection.unique_name, answer) + "\n"
        return json.loads(_run_source(connection, source))
    except ValueError as exc:
        raise KWinScriptError(f"KWin's answer was not JSON: {exc}") from exc
    finally:
        connection.close()


def _connect():
    try:
        return dbus.open_dbus_connection(bus="SESSION")
    except Exception as exc:  # noqa: BLE001 - reported as what it is
        raise KWinScriptError(f"cannot reach the session bus: {exc}") from exc


def _run_source(connection, source: str) -> str:
    plugin = f"snipux-{uuid.uuid4().hex}"
    path = _write(source)
    jeepney = dbus.jeepney()
    rule = jeepney.MatchRule(
        type="method_call", interface=ANSWER_INTERFACE, member=ANSWER_MEMBER
    )
    try:
        with connection.filter(rule) as answers:
            script_id = _call(connection, _SCRIPTING_PATH, _SCRIPTING_INTERFACE,
                              "loadScript", "ss", (path, plugin))[0]
            try:
                _call(connection, f"{_SCRIPTING_PATH}/Script{script_id}",
                      _SCRIPT_INTERFACE, "run", "", ())
                message = _receive(connection, answers)
            finally:
                _call(connection, _SCRIPTING_PATH, _SCRIPTING_INTERFACE,
                      "unloadScript", "s", (plugin,))
    finally:
        os.remove(path)
    # KWin waits for no reply, but one is owed to a method call.
    connection.send(jeepney.new_method_return(message))
    return str(message.body[0])


def _write(source: str) -> str:
    handle, path = tempfile.mkstemp(prefix="snipux-kwin-", suffix=".js")
    with os.fdopen(handle, "w", encoding="utf-8") as script:
        script.write(source)
    return path


def _receive(connection, answers):
    try:
        return connection.recv_until_filtered(answers, timeout=_TIMEOUT_S)
    except TimeoutError as exc:
        raise KWinScriptError("KWin's script did not answer in time") from exc


def _call(connection, path: str, interface: str, method: str, signature: str, body: tuple):
    jeepney = dbus.jeepney()
    address = jeepney.DBusAddress(path, bus_name=_KWIN, interface=interface)
    message = jeepney.new_method_call(address, method, signature or None, body)
    reply = connection.send_and_get_reply(message, timeout=_TIMEOUT_S)
    if reply.header.message_type is jeepney.MessageType.error:
        said = reply.body[0] if reply.body else "unspecified D-Bus error"
        raise KWinScriptError(f"KWin {method}: {said}")
    return reply.body
