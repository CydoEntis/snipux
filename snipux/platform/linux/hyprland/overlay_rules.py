"""Showing the capture overlays without a flash, each on its own output."""

from __future__ import annotations

import json
import re
import time

from PySide6.QtGui import QGuiApplication

from .ctl import evaluates
from .rules import retire_rules_code

_NO_ANIMATION_RULE = (
    "_G.snipux_capture_overlay_rule = "
    "_G.snipux_capture_overlay_rule or hl.window_rule({ "
    "name = 'snipux-capture-overlay', match = { title = "
    "'^snipux-capture-overlay$' }, no_anim = true, "
    "animation = 'none' })"
)

# Bumped whenever the rule's effects change. The rule lives in the
# compositor's Lua state under a name carrying this, and is only built
# when absent, so a snipux updated while Hyprland stays up would
# otherwise go on using the rule an older build left there.
_RULE_VARIABLE = "snipux_capture_overlay_rule_v4_"

# On the end of an overlay's title: leave what is behind it sharp. Hyprland
# blurs behind anything see-through, and reads this rule again whenever a
# title changes, so it can be switched on a window that is up.
_CLEAR = "-clear"
_CLEAR_RULE = (
    "_G.snipux_clear_overlay_rule = _G.snipux_clear_overlay_rule or "
    "hl.window_rule({ name = 'snipux-clear-overlay', enabled = true, "
    f"match = {{ title = '^snipux-capture-overlay-.*{_CLEAR}$' }}, no_blur = true }})"
)


def overlay_title(output: str) -> str:
    return "snipux-capture-overlay-" + re.sub(r"[^A-Za-z0-9_]", "_", output)


def overlay_rule_code(output: str) -> str:
    suffix = re.sub(r"[^A-Za-z0-9_]", "_", output)
    variable = f"{_RULE_VARIABLE}{suffix}"
    # Hyprland keys a rule by its name, so the name carries the version
    # too: reusing an older build's would hand back the rule that was
    # just retired.
    rule_name = f"snipux-capture-overlay-v4-{output}"
    title_pattern = f"^{re.escape(overlay_title(output))}({_CLEAR})?$"
    return (
        f"_G.{variable} = _G.{variable} or hl.window_rule({{ "
        f"name = {json.dumps(rule_name)}, enabled = true, "
        f"match = {{ title = {json.dumps(title_pattern)} }}, "
        "no_anim = true, animation = 'none', float = true, "
        # Pinned, so nothing un-floats it. Hyprland first matches a new
        # window against the *focused* workspace and only then carries
        # it to the output this rule names. Omarchy's floating
        # workspaces (workspace-modes.lua) tag every window that opens
        # on one as "floated by the mode", and tile any such window
        # that turns up on a tiling workspace. So with the pointer on a
        # floating workspace, the overlays for the other monitors were
        # tiled the instant they mapped: each took half of its monitor
        # and squeezed every window there into the other half until the
        # snip ended. That script leaves a pinned window alone, as
        # anything arranging windows must: tiling one would unpin it.
        # It also keeps the frozen frame up across a workspace switch.
        "pin = true, "
        f"monitor = {json.dumps(output + ' silent')}, "
        "move = { 0, 0 }, size = { 'monitor_w', 'monitor_h' }, "
        # No decorations: on a workspace in Omarchy's floating mode
        # every window is given a title bar (hyprbars), and this is not
        # a window anyone should be able to drag or close by one.
        "border_size = 0, rounding = 0, decorate = false, "
        "no_shadow = true })"
    )


class OverlayRules:
    """The rules that show, place and size the capture overlays."""

    # Longer than building every overlay in one snip, far shorter than the
    # gap to the next one.
    _MAX_AGE_S = 1.0

    def __init__(self):
        # Whether the rule that keeps overlays from animating is in place.
        self.ready = False
        self._installed_at: float | None = None
        self._outputs: set[str] = set()

    def skip_map_animation(self, widget) -> bool:
        """Hyprland can apply a rule before the first map. Qt Wayland does not
        support ``setWindowOpacity``; attempting to hide the map animation
        that way leaves the animation visible and prints a warning for every
        overlay surface. Give capture surfaces an exact private title and
        install a runtime-only rule for that title. The rule disappears on a
        Hyprland reload/restart and cannot affect Settings or other windows.
        """
        widget.setWindowTitle("snipux-capture-overlay")
        if not self.ready:
            self.ready = evaluates(_NO_ANIMATION_RULE)
        return self.ready

    def place(self, widget, screen) -> bool:
        """Place a capture surface with a retained, output-specific rule.

        A true fullscreen client makes Hyprland hide every ordinary window
        on that output, then restore them when the snip closes. That is the
        desktop flash. Hyprland's documented static window-rule effects can
        instead float, size and place the surface before its first map,
        covering the same pixels without changing the workspace's fullscreen
        state.
        """
        if not self.ready:
            return False
        if screen is None:
            return False

        output = screen.name()
        if not output:
            return False
        title = overlay_title(output)
        # One snip builds an overlay per screen, and each used to send its
        # own `hyprctl eval` (~4ms a spawn, three screens) before the first
        # window could show. The first one now registers the rule for every
        # screen in a single call and the rest reuse it. This is deliberately
        # per snip rather than per process: a Hyprland reload drops the rules,
        # and the next snip must put them back.
        outputs = [name for name in (s.name() for s in QGuiApplication.screens()) if name]
        if output not in outputs:
            outputs.append(output)
        if not self.install(outputs):
            return False
        # Static rule matching reads the initial title. Set it only after the
        # rule exists, and still before show_on_screen creates the native
        # window with winId().
        widget.setWindowTitle(title)
        return True

    def set_blur_behind(self, widget, blurred: bool) -> None:
        title = widget.windowTitle()
        # Only one `place` has named; any other title is not the rules' to
        # match.
        if not title.startswith("snipux-capture-overlay-"):
            return
        plain = title.removesuffix(_CLEAR)
        widget.setWindowTitle(plain if blurred else plain + _CLEAR)

    def install(self, outputs: list[str]) -> bool:
        """Register the overlay rule for every one of `outputs` in one
        ``hyprctl eval``, unless that was done a moment ago for all of them.
        True when the rules are in place."""
        now = time.monotonic()
        installed_at = self._installed_at
        fresh = (
            installed_at is not None
            and now - installed_at < self._MAX_AGE_S
            and set(outputs) <= self._outputs
        )
        if fresh:
            return True
        code = "\n".join(
            [
                # The trailing underscore spares `skip_map_animation`'s own
                # rule, which has no output in its name.
                retire_rules_code("snipux_capture_overlay_rule_", _RULE_VARIABLE),
                *(overlay_rule_code(name) for name in outputs),
                _CLEAR_RULE,
            ]
        )
        if not evaluates(code):
            return False
        self._installed_at = now
        self._outputs = set(outputs)
        return True
