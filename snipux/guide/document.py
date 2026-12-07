"""A guide as a web page, a PDF or one tall picture."""

from __future__ import annotations

import base64
from html import escape
from pathlib import Path

from PySide6.QtCore import QMarginsF, QSizeF, QUrl, Qt
from PySide6.QtGui import (
    QImage,
    QPageLayout,
    QPageSize,
    QPainter,
    QPdfWriter,
    QTextDocument,
)

from .steps import Guide

FILTERS = "Web page (*.html);;PDF (*.pdf);;Picture (*.png)"
_SUFFIXES = (".html", ".pdf", ".png")
_WIDE, _MARGIN = 1100, 48
# No picture is taller than Qt can paint on.
_TALLEST = 30000
_STYLE = """
body { font: 16px/1.5 system-ui, sans-serif; color: #1d1f24; background: #f3f4f6;
       max-width: 900px; margin: 40px auto; padding: 0 16px; }
section { background: #fff; border: 1px solid #dfe2e7; border-radius: 12px;
          padding: 20px; margin: 20px 0; }
h2 { font-size: 18px; margin: 0 0 14px; }
h2 b { background: #1d1f24; color: #fff; border-radius: 999px; padding: 2px 11px;
       margin-right: 10px; }
img { max-width: 100%; border: 1px solid #dfe2e7; border-radius: 8px; }
"""


def named(path: Path) -> Path:
    """`path`, under a name that says what will be in it."""
    return path if path.suffix.lower() in _SUFFIXES else path.with_name(path.name + ".html")


def write(guide: Guide, path: Path) -> None:
    """As its name asks for. Raises OSError."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        _write_pdf(guide, path)
    elif suffix == ".png":
        if not as_picture(guide).save(str(path), "PNG"):
            raise OSError(f"{path} could not be written")
    else:
        path.write_text(as_page(guide), encoding="utf-8")


def as_page(guide: Guide) -> str:
    """Everything it needs is in it, so it can be sent as it is."""
    title = escape(guide.title or "How to")
    sections = "\n".join(
        f"<section><h2><b>{number}</b>{escape(step.words)}</h2>"
        f'<img alt="Step {number}" src="data:image/png;base64,'
        f'{base64.b64encode(step.png).decode()}"></section>'
        for number, step in enumerate(guide.steps, 1)
    )
    return (
        '<!doctype html>\n<html><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{title}</title><style>{_STYLE}</style></head>\n"
        f"<body><h1>{title}</h1>\n{sections}\n</body></html>\n"
    )


def as_picture(guide: Guide) -> QImage:
    document = _laid_out(guide, _WIDE - 2 * _MARGIN)
    tall = document.size().height() + 2 * _MARGIN
    scale = min(1.0, _TALLEST / tall)
    picture = QImage(
        round(_WIDE * scale), round(tall * scale), QImage.Format.Format_RGB32
    )
    picture.fill(Qt.GlobalColor.white)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.scale(scale, scale)
    painter.translate(_MARGIN, _MARGIN)
    document.drawContents(painter)
    painter.end()
    return picture


def _write_pdf(guide: Guide, path: Path) -> None:
    writer = QPdfWriter(str(path))
    writer.setTitle(guide.title)
    writer.setResolution(96)
    writer.setPageLayout(QPageLayout(
        QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait,
        QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter,
    ))
    room = QSizeF(writer.width(), writer.height())
    document = _laid_out(guide, room.width(), most_tall=room.height() * 0.8)
    document.setPageSize(room)
    painter = QPainter()
    if not painter.begin(writer):
        raise OSError(f"{path} could not be written")
    for page in range(document.pageCount()):
        if page:
            writer.newPage()
        painter.save()
        painter.translate(0, -page * room.height())
        document.drawContents(painter)
        painter.restore()
    painter.end()


def _laid_out(guide: Guide, wide: float, most_tall: float | None = None) -> QTextDocument:
    """As text that Qt sets: it knows little of what a page can ask for."""
    document = QTextDocument()
    document.setDocumentMargin(0)
    parts = [f"<h1>{escape(guide.title or 'How to')}</h1>"]
    for number, step in enumerate(guide.steps, 1):
        name = f"step{number}"
        size = QSizeF(step.size)
        shown = min(wide, size.width())
        if most_tall is not None:
            shown = min(shown, most_tall * size.width() / size.height())
        document.addResource(
            QTextDocument.ResourceType.ImageResource, QUrl(name), step.picture
        )
        parts.append(
            f"<h3>{number}. {escape(step.words)}</h3>"
            f'<p><img src="{name}" width="{int(shown)}"></p>'
        )
    document.setHtml("".join(parts))
    document.setTextWidth(wide)
    return document
