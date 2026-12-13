"""KDE's global shortcut service, kglobalaccel, asked over D-Bus.

Snipux's shortcuts are actions in a desktop entry of its own
(`shortcut_entry`), which the service reads by itself. What is asked here is
only what the entry cannot say: who already has a key, and -- for a key
changed after the service first read the entry -- the new one, since a
shortcut it already knows keeps its old keys.
"""

from __future__ import annotations

from ... import dbus
from ...config import normalise_shortcut

_BUS = "org.kde.kglobalaccel"
_PATH = "/kglobalaccel"
_INTERFACE = "org.kde.KGlobalAccel"
# setShortcutKeys' flag for "these keys, not the ones you remembered".
_NO_AUTOLOADING = 4
# globalShortcutsByKey's match type for the same key exactly.
_EQUAL = 0
_TIMEOUT_S = 2.0
# A QKeySequence goes over D-Bus as four key codes, unused ones 0.
_SEQUENCE_LENGTH = 4

# Snipux's names for modifiers, as Qt spells them.
_QT_MODIFIERS = {"Control": "Ctrl", "Alt": "Alt", "Shift": "Shift", "Super": "Meta"}


def qt_shortcut(shortcut: str) -> str:
    """`Control+Alt+S` as Qt writes it, `Ctrl+Alt+S` -- the form KDE reads
    in a desktop entry's `X-KDE-Shortcuts`."""
    normalised = normalise_shortcut(shortcut) or shortcut
    *modifiers, key = normalised.split("+")
    return "+".join([_QT_MODIFIERS.get(m, m) for m in modifiers] + [key])


def key_codes(shortcut: str) -> list[int]:
    """The shortcut as the four key codes of a QKeySequence."""
    # Here, not at the top: nothing else in setup_desktop loads Qt.
    from PySide6.QtGui import QKeySequence

    sequence = QKeySequence(qt_shortcut(shortcut), QKeySequence.SequenceFormat.PortableText)
    codes = [sequence[i].toCombined() for i in range(sequence.count())]
    return (codes + [0] * _SEQUENCE_LENGTH)[:_SEQUENCE_LENGTH]


def _call(method: str, signature: str, body: tuple):
    """The reply's body, or None where the service could not be asked or
    said no -- every use here is a best effort."""
    jeepney = dbus.jeepney()
    address = jeepney.DBusAddress(_PATH, bus_name=_BUS, interface=_INTERFACE)
    try:
        connection = dbus.open_dbus_connection(bus="SESSION")
    except Exception:  # noqa: BLE001 - no session bus is no answer
        return None
    try:
        reply = connection.send_and_get_reply(
            jeepney.new_method_call(address, method, signature, body), timeout=_TIMEOUT_S
        )
    except Exception:  # noqa: BLE001 - a service that does not answer
        return None
    finally:
        connection.close()
    if reply.header.message_type is jeepney.MessageType.error:
        return None
    return reply.body


def set_keys(action_id: list[str], shortcut: str | None) -> None:
    """Give a shortcut the service already knows `shortcut`'s keys, or
    none. One it does not know yet is left to read the entry."""
    keys = [] if shortcut is None else [(key_codes(shortcut),)]
    _call("setShortcutKeys", "asa(ai)u", (action_id, keys, _NO_AUTOLOADING))


def holders(shortcut: str) -> list[tuple[str, str, str]]:
    """`(component id, component name, action name)` for everything that
    already has `shortcut`; empty where the service cannot say."""
    body = _call("globalShortcutsByKey", "(ai)i", ((key_codes(shortcut),), _EQUAL))
    if not body:
        return []
    found = []
    for info in body[0]:
        try:
            found.append((str(info[2]), str(info[3]), str(info[5])))
        except (IndexError, TypeError):
            continue
    return found
