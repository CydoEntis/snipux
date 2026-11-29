"""Snipux's own block in a Hyprland config file, in either of the two
languages one can be written in: text in, text out."""

from __future__ import annotations

import re
from typing import Iterator

from ..config import normalise_shortcut

LUA_BEGIN = "-- snipux shortcut begin"
LUA_END = "-- snipux shortcut end"
CONF_BEGIN = "# snipux shortcut begin"
CONF_END = "# snipux shortcut end"


def markers(lua: bool) -> tuple[str, str]:
    return (LUA_BEGIN, LUA_END) if lua else (CONF_BEGIN, CONF_END)


def without_our_block(text: str, lua: bool) -> tuple[str, bool]:
    """`text` with the block Snipux wrote taken out, and whether it had one."""
    begin, end = markers(lua)
    pattern = re.compile(
        rf"(?m)^\s*{re.escape(begin)}\s*$.*?^\s*{re.escape(end)}\s*$\n?",
        re.DOTALL,
    )
    cleaned, count = pattern.subn("", text)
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


def binding_block(shortcut: str, command: str, lua: bool) -> str:
    """The lines that bind `shortcut` to `command`, between our markers."""
    begin, end = markers(lua)
    combination, key = _hyprland_spelling(shortcut)
    if lua:
        escaped = command.replace("\\", "\\\\").replace('"', '\\"')
        return f'{begin}\no.bind("{combination}", "Snipux snip", "{escaped}")\n{end}\n'
    modifiers = " ".join(part.strip() for part in combination.split("+")[:-1])
    return f"{begin}\nbind = {modifiers}, {key}, exec, {command}\n{end}\n"


def binding_conflict(text: str, shortcut: str, lua: bool) -> str | None:
    """The line of `text` that already binds `shortcut`, if one does."""
    wanted_mods, wanted_key = _hyprland_spelling(shortcut)
    wanted = {part.strip() for part in wanted_mods.split("+")[:-1]}
    bindings = _lua_bindings(text) if lua else _conf_bindings(text)
    for combination, line in bindings:
        parts = [part.strip().upper() for part in combination.split("+")]
        if parts[-1] == wanted_key and set(parts[:-1]) == wanted:
            return line.strip()
    return None


def _lua_bindings(text: str) -> Iterator[tuple[str, str]]:
    # A bind that has been commented out binds nothing. Omarchy's
    # stock bindings.lua ships with examples commented out, and those
    # were being read as taken: the shortcut was refused over a line
    # that does nothing.
    text = re.sub(r"--\[\[.*?\]\]", "", text, flags=re.S)
    text = "\n".join(line for line in text.split("\n") if not line.lstrip().startswith("--"))
    for match in re.finditer(r'o\.bind\(\s*["\']([^"\']+)["\']', text):
        yield match.group(1), match.group(0)


def _conf_bindings(text: str) -> Iterator[tuple[str, str]]:
    for match in re.finditer(r"(?mi)^\s*bind\s*=\s*([^,]+),\s*([^,]+),[^\n]*$", text):
        modifiers, key = match.group(1).strip(), match.group(2).strip()
        yield f"{modifiers.replace(' ', ' + ')} + {key}", match.group(0)
