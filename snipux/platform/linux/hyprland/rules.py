"""The window rules Snipux leaves in the compositor's Lua state."""

from __future__ import annotations


def retire_rules_code(family: str, keep: str | None = None) -> str:
    """Lua that switches off every rule this or an older snipux left in
    Hyprland's Lua state under a name starting with `family`, except
    those starting with `keep`.

    Hyprland has no "remove rule": a rule object is disabled, then let
    go so the compositor can collect it. Without this each release that
    changed a rule left its predecessor matching the same windows, and
    the recorder left one rule behind for every region ever recorded.
    """
    kept = f" and not k:find('^{keep}')" if keep else ""
    return (
        "for k, v in pairs(_G) do "
        f"if type(k) == 'string' and k:find('^{family}'){kept} then "
        "pcall(function() v:set_enabled(false) end) _G[k] = nil "
        "end end"
    )
