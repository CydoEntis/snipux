"""Pages to scroll, and a window onto them: what the joiner is judged with.

Everything is drawn here, so the true page is known and a joined picture can
be compared with it pixel for pixel.
"""

from __future__ import annotations

import random

from PyQt6.QtCore import QRect, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QImage, QPainter

WORDS = (
    "the quick brown fox jumps over a lazy dog while seven wizards quietly "
    "boxed five dozen liquor jugs and packed my vivid quartz sphinx judging "
    "vows from black page layout scroll window chapter figure number result"
).split()


def blank(width: int, rows: int, colour: str = "white") -> QImage:
    page = QImage(width, rows, QImage.Format.Format_RGB32)
    page.fill(QColor(colour))
    return page


def text_font(pixels: int, bold: bool = False) -> QFont:
    font = QFont()
    font.setPixelSize(pixels)
    font.setBold(bold)
    return font


def draw_text(page: QImage, rect: QRect, seed: int, pixels: int = 15, **kw) -> None:
    """Paragraphs of made-up prose down `rect`, with blank lines between."""
    chance = random.Random(seed)
    painter = QPainter(page)
    painter.setPen(QColor(kw.get("ink", "#222222")))
    painter.setFont(text_font(pixels))
    pitch = kw.get("pitch", round(pixels * 1.5))
    per_line = max(rect.width() // (pixels * 4), 2)
    y = rect.top()
    while y < rect.bottom():
        for _ in range(chance.randint(2, 9)):
            line = " ".join(chance.choice(WORDS) for _ in range(per_line))
            painter.drawText(QRect(rect.left(), y, rect.width(), pitch), 0, line)
            y += pitch
        y += pitch
    painter.end()


def text_page(width: int, rows: int, seed: int = 1, **kw) -> QImage:
    page = blank(width, rows, kw.pop("paper", "white"))
    draw_text(page, QRect(30, 20, width - 60, rows - 20), seed, **kw)
    return page


def picture_page(width: int, rows: int, seed: int = 1) -> QImage:
    """Prose broken up by pictures and by long blank stretches."""
    page, chance, y = blank(width, rows), random.Random(seed), 0
    kind = ""
    while y < rows:
        tall = chance.randint(120, 420)
        kinds = [each for each in ("text", "picture", "blank") if each != kind]
        kind = chance.choice(kinds)
        if kind == "text":
            draw_text(page, QRect(40, y, width - 80, tall), chance.random(), 14)
        elif kind == "picture":
            _draw_picture(page, QRect(60, y, width - 120, tall - 20), chance)
        y += tall
    return page


def _draw_picture(page: QImage, rect: QRect, chance: random.Random) -> None:
    painter = QPainter(page)
    painter.setClipRect(rect)
    painter.fillRect(rect, QColor.fromHsv(chance.randrange(360), 120, 200))
    for _ in range(40):
        painter.setBrush(QColor.fromHsv(chance.randrange(360), 160, 220, 120))
        painter.setPen(Qt.PenStyle.NoPen)
        size = chance.randint(20, 160)
        painter.drawEllipse(
            rect.left() + chance.randrange(max(rect.width(), 1)),
            rect.top() + chance.randrange(max(rect.height(), 1)),
            size,
            size,
        )
    painter.end()


def list_page(width: int, rows: int, pitch: int = 48, seed: int = 1) -> QImage:
    """A list whose rows look alike but for a short label."""
    page, chance = blank(width, rows), random.Random(seed)
    painter = QPainter(page)
    painter.setFont(text_font(14))
    for number, y in enumerate(range(0, rows, pitch)):
        painter.fillRect(0, y, width, 1, QColor("#cccccc"))
        painter.fillRect(14, y + 10, 28, 28, QColor("#8899cc"))
        painter.drawText(60, y + 30, f"Item {number}: {chance.choice(WORDS)}")
        painter.drawText(width - 120, y + 30, "Open")
    painter.end()
    return page


def same_rows_page(width: int, rows: int, pitch: int = 40) -> QImage:
    """A table with every row the same."""
    page = blank(width, rows)
    painter = QPainter(page)
    painter.setFont(text_font(14))
    for y in range(0, rows, pitch):
        painter.fillRect(0, y, width, 1, QColor("#999999"))
        painter.drawText(20, y + 26, "pending    0.00    n/a    pending")
    painter.end()
    return page


class Window:
    """A window `rows` high onto `page`, with whatever stays put in it."""

    def __init__(self, page: QImage, rows: int, **parts):
        self.page, self.rows = page, rows
        self.header = parts.get("header", 0)
        self.footer = parts.get("footer", 0)
        self.sidebar = parts.get("sidebar", 0)
        self.scrollbar = parts.get("scrollbar", False)
        self.button = parts.get("button", False)
        self.animated: QRect | None = parts.get("animated")
        self.noise = parts.get("noise", 0)
        self._chance = random.Random(7)
        # How much of the page shows under the header and over the footer.
        self.view_rows = rows - self.header - self.footer
        self.furthest = page.height() - self.view_rows

    def frame(self, top: float) -> QImage:
        """What the window shows scrolled `top` rows down; a fraction is
        resampled, as a smooth scroll caught halfway is."""
        shown = blank(self.page.width(), self.rows)
        painter = QPainter(shown)
        first, part = int(top), top - int(top)
        for source, share in ((first, 1.0), (first + 1, part)):
            painter.setOpacity(share)
            painter.drawImage(
                0, self.header, self.page, 0, source, self.page.width(), self.view_rows
            )
        painter.end()
        self._draw_furniture(shown, top)
        self._draw_noise(shown)
        return shown

    def truth(self, top: float = 0, end: float | None = None) -> QImage:
        """The picture a scroll from `top` to `end` should give."""
        end = self.furthest if end is None else end
        body = round(end - top) + self.view_rows
        whole = blank(self.page.width(), body + self.header + self.footer)
        noise, self.noise = self.noise, 0
        painter = QPainter(whole)
        painter.drawImage(
            0, self.header, self.page, 0, round(top), self.page.width(), body
        )
        first, last = self.frame(top), self.frame(end)
        self.noise = noise
        painter.drawImage(0, 0, first, 0, 0, first.width(), self.header)
        if self.footer:
            painter.drawImage(
                0, body + self.header, last, 0, self.rows - self.footer, last.width(), -1
            )
        painter.end()
        return whole

    def _draw_furniture(self, shown: QImage, top: float) -> None:
        width = shown.width()
        painter = QPainter(shown)
        painter.setFont(text_font(16, bold=True))
        if self.header:
            painter.fillRect(0, 0, width, self.header, QColor("#20304a"))
            painter.setPen(QColor("white"))
            painter.drawText(20, self.header - 14, "Site name   Home   Docs   Blog")
        if self.footer:
            y = self.rows - self.footer
            painter.fillRect(0, y, width, self.footer, QColor("#f2d060"))
            painter.setPen(QColor("black"))
            painter.drawText(20, y + 24, "This site uses cookies   Accept   No")
        if self.sidebar:
            painter.fillRect(0, self.header, self.sidebar, self.view_rows, QColor("#eeeeee"))
            painter.setPen(QColor("black"))
            for number, y in enumerate(range(self.header + 24, self.rows - self.footer, 30)):
                painter.drawText(10, y, f"{WORDS[number % len(WORDS)]} menu")
        if self.button:
            painter.setBrush(QColor("#d03050"))
            painter.drawEllipse(width - 84, self.rows - 84, 60, 60)
        if self.scrollbar:
            share = self.view_rows / self.page.height()
            painter.fillRect(width - 16, self.header, 16, self.view_rows, QColor("#e0e0e0"))
            painter.fillRect(
                QRectF(
                    width - 14,
                    self.header + top * share,
                    12,
                    max(self.view_rows * share, 24),
                ),
                QColor("#909090"),
            )
        painter.end()
        self._draw_animated(shown, top)

    def _draw_animated(self, shown: QImage, top: float) -> None:
        """A block of the page, at `animated` on it, different every time."""
        if self.animated is None:
            return
        painter = QPainter(shown)
        view = QRect(0, self.header, shown.width(), self.view_rows)
        rect = self.animated.translated(0, round(self.header - top))
        painter.setClipRect(view & rect)
        painter.fillRect(rect, QColor.fromHsv(self._chance.randrange(360), 200, 220))
        for _ in range(60):
            painter.setBrush(QColor.fromHsv(self._chance.randrange(360), 200, 250))
            painter.drawEllipse(
                rect.left() + self._chance.randrange(rect.width()),
                rect.top() + self._chance.randrange(rect.height()),
                40,
                40,
            )
        painter.end()

    def _draw_noise(self, shown: QImage) -> None:
        if not self.noise:
            return
        bits = shown.bits()
        bits.setsize(shown.sizeInBytes())
        for _ in range(shown.width() * shown.height() // 8):
            at = self._chance.randrange(len(bits))
            level = bits[at][0] if isinstance(bits[at], bytes) else bits[at]
            level += self._chance.randint(-self.noise, self.noise)
            bits[at] = bytes([min(max(level, 0), 255)])


def join(window: Window, tops, joiner=None):
    """Feed a joiner the frames at `tops`; the joiner and what each did."""
    from snipux.scrolling.joining import Joiner

    joiner = joiner or Joiner()
    return joiner, [joiner.add(window.frame(top)) for top in tops]


def differing_rows(left: QImage, right: QImage, columns: int | None = None) -> list[int]:
    """Rows that are not the same, over the first `columns` of them."""
    if left.size() != right.size():
        return [-1]
    width = (columns or left.width()) * 4
    return [
        y
        for y in range(left.height())
        if left.constScanLine(y).asstring(width)
        != right.constScanLine(y).asstring(width)
    ]
