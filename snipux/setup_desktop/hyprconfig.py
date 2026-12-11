"""Snipux's own blocks in a Hyprland config file, in either of the two
languages one can be written in: text in, text out."""

from __future__ import annotations

import re
from typing import Iterator

from ..config import normalise_shortcut
from .actions import SNIP, ShortcutAction


def markers(action: ShortcutAction, lua: bool) -> tuple[str, str]:
    comment = "--" if lua else "#"
    return f"{comment} {action.hypr_marker} begin", f"{comment} {action.hypr_marker} end"


# The snip block's own, by name.
LUA_BEGIN, LUA_END = markers(SNIP, lua=True)
CONF_BEGIN, CONF_END = markers(SNIP, lua=False)

# `o.bind`, `o.rebind`, `o.bind_toggle`, `o.bind_hold` and Hyprland's own
# `hl.bind` all take the combination as their first argument.
_LUA_BIND_RE = re.compile(r'(?:\bo\.(?:re)?bind\w*|\bhl\.bind)\(\s*["\']([^"\']+)["\']')
_LUA_UNBIND_RE = re.compile(r'\bhl\.unbind\(\s*["\']([^"\']+)["\']')
# `bindd`, `bindel` and the rest are binds too, with flags.
_CONF_BIND_RE = re.compile(r"(?mi)^\s*bind[a-z]*\s*=\s*([^,\n]*),\s*([^,\n]+),[^\n]*$")


def _block_pattern(action: ShortcutAction, lua: bool) -> re.Pattern:
    begin, end = markers(action, lua)
    return re.compile(
        rf"(?m)^\s*{re.escape(begin)}\s*$.*?^\s*{re.escape(end)}\s*$\n?",
        re.DOTALL,
    )


def block_in(text: str, action: ShortcutAction, lua: bool) -> str | None:
    """The block Snipux wrote in `text` for `action`, if it has one."""
    match = _block_pattern(action, lua).search(text)
    return match.group(0).strip() + "\n" if match is not None else None


def without_our_block(
    text: str, lua: bool, action: ShortcutAction = SNIP
) -> tuple[str, bool]:
    """`text` with the block Snipux wrote for `action` taken out, and whether
    it had one."""
    cleaned, count = _block_pattern(action, lua).subn("", text)
    return cleaned.rstrip() + ("\n" if cleaned.strip() else ""), bool(count)


def _hyprland_spelling(shortcut: str) -> tuple[str, str]:
    """`CTRL + ALT + S`, and its last part alone."""
    normalised = normalise_shortcut(shortcut) or shortcut
    fields = normalised.split("+")
    modifiers = {
        "Control": "CTRL",
        "Alt": "ALT",
        "Shift": "SHIFT",
        "Super": "SUPER",
    }
    return " + ".join(modifiers.get(field, field.upper()) for field in fields), fields[-1].upper()


def binding_block(
    shortcut: str, command: str, lua: bool, action: ShortcutAction = SNIP
) -> str:
    """The lines that bind `shortcut` to `command`, between our markers."""
    begin, end = markers(action, lua)
    combination, key = _hyprland_spelling(shortcut)
    if lua:
        escaped = command.replace("\\", "\\\\").replace('"', '\\"')
        return f'{begin}\no.bind("{combination}", "{action.hypr_label}", "{escaped}")\n{end}\n'
    modifiers = " ".join(part.strip() for part in combination.split("+")[:-1])
    return f"{begin}\nbind = {modifiers}, {key}, exec, {command}\n{end}\n"


def _keys(combination: str) -> tuple[frozenset[str], str]:
    """`SUPER + CTRL + r` as its modifiers and its key, so two spellings of
    one combination compare equal."""
    *modifiers, key = (part.strip().upper() for part in combination.split("+"))
    # A .conf bind with no modifiers reads as one empty one.
    return frozenset(filter(None, modifiers)), key


def binding_conflict(text: str, shortcut: str, lua: bool) -> str | None:
    """The line of `text` that already binds `shortcut`, if one does."""
    wanted = _keys(_hyprland_spelling(shortcut)[0])
    bindings = _lua_bindings(text) if lua else _conf_bindings(text)
    for combination, line in bindings:
        if _keys(combination) == wanted:
            return line.strip()
    return None


def releases(text: str, shortcut: str) -> bool:
    """Whether the Lua in `text` takes `shortcut` off whatever held it."""
    wanted = _keys(_hyprland_spelling(shortcut)[0])
    return any(
        _keys(match.group(1)) == wanted
        for match in _LUA_UNBIND_RE.finditer(_without_lua_comments(text))
    )


def _without_lua_comments(text: str) -> str:
    # A bind that has been commented out binds nothing. Omarchy's
    # stock bindings.lua ships with examples commented out, and those
    # were being read as taken: the shortcut was refused over a line
    # that does nothing.
    text = re.sub(r"--\[\[.*?\]\]", "", text, flags=re.S)
    return "\n".join(line for line in text.split("\n") if not line.lstrip().startswith("--"))


def _lua_bindings(text: str) -> Iterator[tuple[str, str]]:
    for match in _LUA_BIND_RE.finditer(_without_lua_comments(text)):
        yield match.group(1), match.group(0)


def _conf_bindings(text: str) -> Iterator[tuple[str, str]]:
    for match in _CONF_BIND_RE.finditer(text):
        modifiers, key = match.group(1).strip(), match.group(2).strip()
        yield f"{modifiers.replace(' ', ' + ')} + {key}", match.group(0)
