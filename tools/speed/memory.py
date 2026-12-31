"""Memory of this process and every process it started, in MB."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def measure() -> dict[str, int]:
    """On Linux what each has for itself plus its share of the rest (PSS), on
    Windows what each has for itself (USS): there is no share to be had."""
    sizes = _on_windows() if sys.platform == "win32" else _on_linux(os.getpid())
    return {"mb": round(sum(sizes)), "processes": len(sizes)}


def _on_linux(process: int) -> list[float]:
    try:
        lines = Path(f"/proc/{process}/smaps_rollup").read_text().splitlines()
    except OSError:
        return []
    own = next((int(line.split()[1]) for line in lines if line.startswith("Pss:")), 0)
    sizes = [own / 1024]
    for thread in Path(f"/proc/{process}/task").iterdir():
        for child in (thread / "children").read_text().split():
            sizes += _on_linux(int(child))
    return sizes


def _on_windows() -> list[float]:
    import psutil

    sizes = []
    this = psutil.Process()
    for process in (this, *this.children(recursive=True)):
        try:
            sizes.append(process.memory_full_info().uss / 2**20)
        except psutil.Error:
            pass
    return sizes
