"""Generates every app-icon size, and the large `snipux.png`, from the
Snipux mark: four lime corner brackets and the select-tool cursor.

The large sizes used to be a downscale of an older, detailed master (a
dark rounded window with title-bar dots, a dashed marquee and a cursor),
and only 16/24/32px were drawn from this simplified mark -- SNX-102, because
the detailed scene blurs into nothing below 48px. That left two different
logos depending on size: the Start menu tile and the Linux app grid showed
the old one, the title bar and the tray the new one. Now every size is this
mark, drawn directly at its own resolution rather than scaled.

Run this after changing the design (colours, proportions, the cursor
shape) to regenerate `snipux-<size>.png` and `snipux.png` in this
directory. Nothing downstream has to change: `setup_desktop.install_icons()`
(the Linux hicolor theme) and `setup_desktop.render_ico()` (the Windows
.ico, via `packaging/windows/build_icon.py`) both read whatever
`snipux-<size>.png` files are here.

    QT_QPA_PLATFORM=offscreen python snipux/design/logo/generate_icons.py

PySide6 only, no Pillow/numpy -- CLAUDE.md's "no imaging dependency" rule
applies to build tooling too.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from snipux.design import tokens
from snipux.design.mark import render_mark

_HERE = Path(__file__).resolve().parent

SIZES = (16, 24, 32, 48, 64, 128, 256, 512)
# The unsized master: what the website and anything wanting a big copy use.
MASTER_SIZE = 1284


def main() -> None:
    # A QApplication is needed for QPainter/QImage/QSvgRenderer even though
    # nothing is shown -- the same requirement test_design.py's `qapp`
    # fixture documents for `design.icon()`.
    app = QApplication.instance() or QApplication([])

    targets = [(size, _HERE / f"snipux-{size}.png") for size in SIZES]
    targets.append((MASTER_SIZE, _HERE / "snipux.png"))
    for size, path in targets:
        if not render_mark(size, QColor(tokens.Color.ACCENT)).save(str(path), "PNG"):
            raise SystemExit(f"failed to write {path}")
        print(f"wrote {path}")

    del app


if __name__ == "__main__":
    main()
