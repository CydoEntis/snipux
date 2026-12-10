"""Keeping other people's windows maximised while a snip is up.

Omarchy's floating workspaces (workspace-modes.lua, `unmaximize_others`) give
a maximised window the workspace to itself only until another window opens
there, then drop it back to its own size so the two can share. That is right
for an application and wrong for the overlay, which is a picture of the
desktop rather than a window on it: every snip shrank whatever was maximised
on a floating workspace, on every monitor, and left it shrunk. The script asks
no question a window rule could answer -- it leaves out neither pinned nor
floating windows -- so the windows are put back instead.

Put back from inside Hyprland, by a handler of our own on the same event: it
runs after Omarchy's, before a frame is drawn, so nothing is seen to move.
Putting them back from here, once the surface is listed, is visible wherever
Snipux's surface does not cover the window: the result card is a small one, and
the maximised window under it shrank and slid back after every capture.
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass

from snipux import log

from .ctl import clients, evaluate

# Registered once for as long as the Lua state lasts; a config reload drops it
# and the next surface puts it back. What to restore is filed under the title
# of the surface that is about to open, and used once.
_ON_OPEN = """
_G.snipux_maximised_before = _G.snipux_maximised_before or {}
_G.snipux_remaximise_v1 = _G.snipux_remaximise_v1 or hl.on("window.open", function(opened)
  local before = _G.snipux_maximised_before[opened.title]
  if not before then return end
  _G.snipux_maximised_before[opened.title] = nil
  for _, window in ipairs(hl.get_windows()) do
    local workspace = before[window.address]
    if workspace and window.fullscreen == 0 and window.workspace
        and window.workspace.id == workspace then
      hl.dispatch(hl.dsp.window.fullscreen({ mode = "maximized", action = "set", window = window }))
    end
  end
end)
"""

# Hyprland's fullscreen mode for a maximised window. One in true fullscreen is
# left alone by Omarchy.
_MAXIMISED = 1


@dataclass
class _Watch:
    # The address of each window that was maximised, and its workspace.
    before: dict[str, int | None]
    # The surfaces that may un-maximise them by opening.
    titles: set[str]


class MaximisedWindows:
    """Notes which windows are maximised before a surface maps, and maximises
    again whichever of them no longer is once it has."""

    # How long a list read beside the screenshot stays good for the overlays
    # shown straight after it.
    _NOTED_TTL_S = 1.0
    # How often Hyprland is asked whether the surfaces have mapped, how long
    # to go on asking, and how long to keep watching once they have.
    _POLL_S = 0.02
    _WAIT_S = 1.5
    _SETTLE_S = 0.2

    def __init__(self):
        self._lock = threading.Lock()
        self._watch: _Watch | None = None
        self._noted: tuple[float, dict[str, int | None]] | None = None

    def note(self) -> None:
        """Read the list now, while nothing of Snipux's is on screen: once an
        overlay maps, Omarchy has already un-maximised them."""
        maximised = _maximised_windows()
        if maximised is not None:
            self._noted = time.monotonic(), maximised

    def keep(self, title: str) -> None:
        """The surface titled `title` is about to map.

        The handler is in place before this returns. Checking that it worked,
        for a Hyprland without `hl.on`, happens on a thread: each question is a ~4ms
        `hyprctl` spawn, and there are several. Nothing is started when
        nothing is maximised, which is most snips.
        """
        if not title:
            return
        before = self._watch_for(title)
        if before:
            evaluate(on_open_code(title, before))

    def _watch_for(self, title: str) -> dict[str, int | None] | None:
        """Start or join the watch for `title`; what was maximised before."""
        with self._lock:
            if self._watch is not None:
                # The overlays of one snip are shown back to back: they share
                # the list read before the first of them mapped.
                self._watch.titles.add(title)
                return self._watch.before
            before = self._take_noted()
            if before is None:
                before = _maximised_windows()
            if not before:
                return None
            self._watch = watch = _Watch(before, {title})
        threading.Thread(
            target=self._restore_when_mapped,
            args=(watch,),
            name="snipux-keep-maximised",
            daemon=True,
        ).start()
        return before

    def _take_noted(self) -> dict[str, int | None] | None:
        noted, self._noted = self._noted, None
        if noted is None or time.monotonic() - noted[0] >= self._NOTED_TTL_S:
            return None
        return noted[1]

    def _restore_when_mapped(self, watch: _Watch) -> None:
        try:
            self._restore_until_settled(watch)
        except Exception as exc:  # noqa: BLE001 - tidying the desktop must never take a snip down
            log.note(f"Note: a window could not be kept maximised: {exc!r}")
            with self._lock:
                self._watch = None

    def _restore_until_settled(self, watch: _Watch) -> None:
        deadline = time.monotonic() + self._WAIT_S
        settled_at: float | None = None
        while True:
            with self._lock:
                titles = set(watch.titles)
            mapped = restore(watch.before, titles)
            now = time.monotonic()
            with self._lock:
                if not mapped or titles != watch.titles:
                    settled_at = None
                elif settled_at is None:
                    settled_at = now
                settled = settled_at is not None and now - settled_at >= self._SETTLE_S
                if settled or now >= deadline:
                    # Under the lock that adds a title, so a surface shown
                    # now starts a watch of its own.
                    self._watch = None
                    return
            time.sleep(self._POLL_S)


def on_open_code(title: str, before: dict[str, int | None]) -> str:
    """Lua that maximises the windows of `before` again as the surface titled
    `title` opens."""
    listed = ", ".join(
        f"[{json.dumps(address)}] = {workspace}"
        for address, workspace in before.items()
        if workspace is not None
    )
    return f"{_ON_OPEN}_G.snipux_maximised_before[{json.dumps(title)}] = {{ {listed} }}"


def restore(before: dict[str, int | None], titles: set[str]) -> bool:
    """One look: True once Hyprland lists every surface in `titles`, having
    maximised again each window of `before` that no longer is.

    Nothing is touched until then -- Omarchy un-maximises as a surface maps,
    so maximising any sooner would only be undone. A window that has since
    closed or moved to another workspace is left as it is.
    """
    listed = clients()
    if listed is None or not titles <= _own_mapped_titles(listed):
        return False
    for client in listed:
        address = client["address"]
        if (
            address in before
            and client.get("fullscreen") == 0
            and _workspace_id(client) == before[address]
        ):
            evaluate(
                "hl.dispatch(hl.dsp.window.fullscreen({ mode = 'maximized', "
                f"action = 'set', window = {json.dumps('address:' + address)} }}))"
            )
    return True


def _own_mapped_titles(listed: list[dict]) -> set:
    return {
        client.get("title")
        for client in listed
        if client.get("pid") == os.getpid() and client.get("mapped", True)
    }


def _maximised_windows() -> dict[str, int | None] | None:
    """None when Hyprland could not be asked."""
    listed = clients()
    if listed is None:
        return None
    return {
        client["address"]: _workspace_id(client)
        for client in listed
        if client.get("fullscreen") == _MAXIMISED
    }


def _workspace_id(client: dict) -> int | None:
    workspace = client.get("workspace")
    return workspace.get("id") if isinstance(workspace, dict) else None
