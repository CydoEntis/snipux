"""What Hyprland has bound right now, as Snipux spells shortcuts."""

from __future__ import annotations

from snipux import handoff, setup_desktop
from snipux.i18n import tr

from . import ctl

# wlroots' modifier bits, in the order a Snipux shortcut names them.
_MODIFIERS = ((4, "Control"), (8, "Alt"), (1, "Shift"), (64, "Super"))
# Caps Lock, Mod2, Mod3 and Mod5: no shortcut of Snipux's can ask for these.
_OTHER_MODIFIERS = 2 | 16 | 32 | 128

# A bind made by `code:` names no key. These are the ones Omarchy makes so.
_KEYCODES = {
    **{10 + index: digit for index, digit in enumerate("1234567890")},
    20: "minus",
    21: "equal",
    49: "grave",
}


def live() -> list[tuple[str, str]] | None:
    """Every bound combination as `("Super+Q", "Close window")`, Snipux's own
    left out. None when Hyprland could not be asked."""
    listed = ctl.query("binds")
    if not isinstance(listed, list):
        return None
    found = []
    for bind in listed:
        if not isinstance(bind, dict) or _passed_over(bind):
            continue
        combination = _combination(bind)
        if combination is not None:
            found.append((combination, _what_it_does(bind)))
    return found


def _passed_over(bind: dict) -> bool:
    # A submap's keys are only taken while inside it.
    return bool(bind.get("mouse") or bind.get("submap") or _is_ours(bind))


def _is_ours(bind: dict) -> bool:
    """A Lua config's bind carries our description; a .conf one carries only
    the command, which names the resident's socket."""
    ours = {action.hypr_label for action in setup_desktop.ACTIONS}
    return bind.get("description") in ours or handoff.SERVER_NAME in str(bind.get("arg", ""))


def _combination(bind: dict) -> str | None:
    mask = bind.get("modmask", 0)
    key = bind.get("key") or _KEYCODES.get(bind.get("keycode"))
    if not key or mask & _OTHER_MODIFIERS:
        return None
    return "+".join([name for bit, name in _MODIFIERS if mask & bit] + [key])


def _what_it_does(bind: dict) -> str:
    if bind.get("description"):
        return bind["description"]
    dispatcher = str(bind.get("dispatcher", ""))
    # A Lua bind's dispatcher is a function's address and its arg a number.
    if not dispatcher or dispatcher.startswith(("HL.", "function:", "__lua")):
        return tr("a binding with no description")
    return f"{dispatcher} {bind.get('arg', '')}".strip()
