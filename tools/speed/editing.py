"""A real recording opened and exported in the editor, as a person does it."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from snipux import setup_desktop
from snipux.history import Action

from .watching import Gaps, spin, until

_SIZE, _RATE, _SECONDS = "2558x1438", 30, 24
_LONG_TIMES = 10
_OPEN_MS, _EXPORT_MS = 30000, 170000
_QUIET_S = 2.5
_FOOTER = """(() => {
  const found = document.querySelector('.gu-exporting');
  const words = [...document.querySelectorAll('.gu-toast')].map((each) => each.innerText);
  return JSON.stringify([found ? found.innerText : '', words.join(' ')]);
})()"""


def recordings(folder: Path, ffmpeg: str) -> tuple[Path, Path]:
    """Something as heavy as a game: 24 seconds, and the same for minutes."""
    folder.mkdir(parents=True, exist_ok=True)
    short, long = folder / "Short.mp4", folder / "Long.mp4"
    if not long.is_file():
        _run(ffmpeg, "-f", "lavfi", "-i", f"testsrc2=size={_SIZE}:rate={_RATE}",
             "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000",
             "-t", str(_SECONDS), "-vf", "noise=alls=14:allf=t", "-pix_fmt", "yuv420p",
             "-c:v", "libopenh264", "-b:v", "24M", "-g", "60", "-c:a", "aac", str(short))
        _run(ffmpeg, "-stream_loop", str(_LONG_TIMES - 1), "-i", str(short),
             "-c", "copy", str(long))
    return short, long


def _run(ffmpeg: str, *arguments: str) -> None:
    subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-y", *arguments], check=True)


def remember(paths: list[Path]) -> None:
    for path in paths:
        setup_desktop.add_recent_capture(path)


def open_from_recents(controller, path: Path) -> dict:
    controller.open_history()
    spin(2500)
    overlay = controller.history.overlay
    entry = next(each for each in overlay.rail.entries if each == path)
    return _opening(controller, path, lambda: overlay.acted.emit(Action.EDIT, entry))


def open_from_the_side(controller, path: Path) -> dict:
    window = controller.editors.window
    return _opening(controller, path, lambda: window.sidebar.recentPicked.emit(path))


def _opening(controller, path: Path, click) -> dict:
    gaps, start = Gaps(), time.perf_counter()
    click()
    returned = time.perf_counter()
    until(lambda: _page_of(controller, path) is not None, _OPEN_MS)
    page = _page_of(controller, path)
    canvas, rail = page.canvas, page.rail
    pictured = until(lambda: canvas.current_frame() is not None, _OPEN_MS)
    film: dict[str, float] = {}
    page.probes.filmed.connect(lambda: film.setdefault("at", time.perf_counter()))
    drawn = until(lambda: controller.editors.window.entis.is_drawing, _OPEN_MS)
    until(lambda: "at" in film, _OPEN_MS)
    filmed = film.get("at")
    until(lambda: bool(rail.film.peaks), 8000)
    heard = time.perf_counter()
    # Work that was put off is work still to come.
    until(lambda: time.perf_counter() - max(heard, gaps.last) > _QUIET_S, _OPEN_MS)
    return {
        "returned": _ms(start, returned), "picture": _ms(start, pictured),
        "page": _ms(start, drawn), "film": _ms(start, filmed), "sound": _ms(start, heard),
        **gaps.after(pictured), **gaps.stop(start),
    }


def export_a_cut(controller, path: Path, picture) -> dict:
    """The first third of it taken out, and the button pressed."""
    page, window = _page_of(controller, path), controller.editors.window
    window._show(page)
    spin(500)
    page.state.start = page.state.duration / 3
    page._on_trim_changed()
    spin(600)
    seen: list[tuple[float, str, str]] = []
    gaps, start = Gaps(), time.perf_counter()
    page.exporting.run(ask=False)
    returned = time.perf_counter()
    exporter = type(page.exporting.exporter).__name__
    taken = False
    until_end = time.perf_counter() + _EXPORT_MS / 1000
    while page.is_exporting and time.perf_counter() < until_end:
        _read(window, seen)
        spin(60)
        if not taken and page.status.progress and page.status.progress >= 30:
            taken = True
            picture("exporting")
    ended, was_busy = time.perf_counter(), page.is_exporting
    spin(700)
    _read(window, seen)
    spin(200)
    picture("exported")
    said = [each for each in seen if "%" in each[1]]
    return {
        "exporter": exporter, "returned": _ms(start, returned),
        "progress_seen": _ms(start, said[0][0]) if said else None,
        "percents": len({each[1] for each in said}), "first_said": said[0][1] if said else "",
        "whole": _ms(start, ended), "finished": not was_busy,
        "last_said": seen[-1][1:] if seen else "", **gaps.stop(start),
    }


def _read(window, seen: list) -> None:
    import json

    def heard(answer) -> None:
        if answer:
            seen.append((time.perf_counter(), *json.loads(answer)))

    window.entis.page().runJavaScript(_FOOTER, 0, heard)


def _page_of(controller, path: Path):
    window = controller.editors.window
    return None if window is None else window.page_for(path)


def _ms(start: float, at: float | None) -> int | None:
    return None if at is None else round((at - start) * 1000)
