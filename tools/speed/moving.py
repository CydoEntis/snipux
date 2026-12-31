"""What Recents looks like in each frame, from the shortcut to standing still."""

from __future__ import annotations

import json
import time
from pathlib import Path

from PySide6.QtCore import QSize, Qt

from . import samples
from .editing import remember
from .watching import Gaps, spin, until

_HOW_MANY = 24
_WATCHED_MS = 3500
# In the page: when each frame was, where the cards were, and which had a picture.
_WATCH = """(() => {
  if (window.__seen) return;
  const seen = window.__seen = [];
  const look = () => {
    const cards = [...document.querySelectorAll('.gu-media')];
    const shown = cards.filter((card) => {
      const at = card.getBoundingClientRect();
      return at.right > 0 && at.left < innerWidth && at.bottom > 0 && at.top < innerHeight;
    });
    const at = shown.map((card) => {
      const box = card.getBoundingClientRect();
      const see = +getComputedStyle(card.closest('li') || card).opacity;
      return [box.x, box.y, box.width, see].map((n) => Math.round(n * 10)).join(',');
    }).join(' ');
    const images = shown.map((card) => card.querySelector('.gu-media__face img')).filter(Boolean);
    const there = images.filter((img) => img.complete && +getComputedStyle(img).opacity > 0.98);
    seen.push([Date.now(), shown.length, images.length, there.length, at]);
    if (seen.length < 600) requestAnimationFrame(look);
  };
  requestAnimationFrame(look);
})()"""


def many(folder: Path) -> None:
    """Snips as big as a screen, one after another."""
    folder.mkdir(parents=True, exist_ok=True)
    made = []
    for place in range(_HOW_MANY):
        path = folder / f"Snip {place:02}.png"
        big = samples.picture(f"Snip {place}", place).scaled(
            QSize(2560, 1440), Qt.AspectRatioMode.IgnoreAspectRatio
        )
        big.save(str(path))
        made.append(path)
    remember(made)
    # What the app does while nobody waits, held up by making these.
    spin(4000)


def put_up(controller, picture) -> dict:
    gaps, start, clock = Gaps(), time.perf_counter(), time.time() * 1000
    controller.open_history()
    returned = time.perf_counter()
    overlay = controller.history.overlay
    until(lambda: overlay.isVisible(), 3000)
    page = overlay.entis.page()
    ends = time.perf_counter() + _WATCHED_MS / 1000
    while time.perf_counter() < ends:
        page.runJavaScript(_WATCH)
        spin(15)
    found = _told(page, "JSON.stringify(window.__seen || [])")
    stalls = gaps.stop(start)
    picture("recents-many")
    pulled = _pulled(page, overlay)
    overlay.close()
    spin(900)
    return {
        "returned": round((returned - start) * 1000), **_summed(json.loads(found or "[]"), clock),
        **stalls, **pulled,
    }


def _pulled(page, overlay) -> dict:
    """The wheel turned once: how long until nothing moves."""
    page.runJavaScript("window.__seen = null")
    spin(50)
    clock = time.time() * 1000
    page.runJavaScript(_WATCH)
    page.runJavaScript(
        "document.querySelector('.gu-line')?.dispatchEvent("
        "new WheelEvent('wheel', {deltaY: 240, bubbles: true, cancelable: true}))"
    )
    spin(3000)
    found = json.loads(_told(page, "JSON.stringify(window.__seen || [])") or "[]")
    summed = _summed(found, clock)
    return {f"wheel_{name}": summed.get(name) for name in ("still", "slowest", "frames_moving")}


def _told(page, script: str):
    answer: list = []
    page.runJavaScript(script, 0, answer.append)
    until(lambda: bool(answer), 3000)
    return answer[0] if answer else None


def _summed(seen: list, clock: float) -> dict:
    """From frames to numbers: first card, all of them, all their pictures,
    and the last thing that moved."""
    frames = [each for each in seen if each[1]]
    if not frames:
        return {"cards": None}
    last = frames[-1]
    moved = [now for before, now in zip(frames, frames[1:]) if before[4] != now[4]]
    whole = next(each for each in frames if each[1] == last[1])
    pictured = next((each for each in frames if each[2] and each[3] >= last[3]), None)
    still = moved[-1][0] if moved else frames[0][0]
    steps = [b[0] - a[0] for a, b in zip(frames, frames[1:]) if a[0] <= still]
    return {
        "cards": round(frames[0][0] - clock), "all_cards": round(whole[0] - clock),
        "pictures": None if pictured is None else round(pictured[0] - clock),
        "still": round(still - clock), "frames_moving": len(moved),
        "slowest": max(steps, default=0), "late": sum(step > 25 for step in steps),
        "shown": last[1],
    }
