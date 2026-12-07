"""Every detector, in order, over every line."""

from __future__ import annotations

from PySide6.QtCore import QRectF

from .custom import CustomList, custom_in_line, custom_list
from .forms import form_fields
from .labelled import labels_in_line
from .labels import LABELS
from .private_keys import private_key_blocks
from .shapes import shapes_in_line
from .tied import tied_values_in_line
from .words import Finding, RecognizedWord


def find_sensitive(
    lines: list[list[RecognizedWord]], custom: CustomList | dict | None = None
) -> list[Finding]:
    """Every sensitive value in `lines`.

    `lines` is OCR's own grouping: each inner list is one line of text in
    reading order. Lines may come from more than one reading of the same
    image; nothing here assumes they are unique or sorted.

    `custom` is the user's own list, either prepared by `custom_list` or the
    raw three lists to prepare here.
    """
    if not isinstance(custom, CustomList):
        custom = custom_list(custom)
    labels = LABELS if not custom.labels else {**LABELS, **{label: "text" for label in custom.labels}}
    lines = [list(line) for line in lines if line]
    taken: set[tuple[int, int]] = set()
    findings: list[Finding] = []

    def claim(kind: str, line_index: int, indexes) -> None:
        indexes = [i for i in indexes if (line_index, i) not in taken]
        if not indexes:
            return
        taken.update((line_index, i) for i in indexes)
        rect = QRectF(lines[line_index][indexes[0]].image_rect)
        for i in indexes[1:]:
            rect = rect.united(lines[line_index][i].image_rect)
        findings.append(Finding(kind, rect))

    for line_index, line in enumerate(lines):
        local: set[int] = set()
        # The user's own entries first: they say outright that this text is
        # sensitive, which no rule here should get to reinterpret.
        for kind, indexes in custom_in_line(line, local, custom):
            local.update(indexes)
            claim(kind, line_index, indexes)
        for rule in (tied_values_in_line, shapes_in_line, labels_in_line):
            for kind, indexes in rule(line, local, labels):
                local.update(indexes)
                claim(kind, line_index, indexes)

    for kind, line_index, indexes in private_key_blocks(lines, taken):
        claim(kind, line_index, indexes)
    for kind, line_index, indexes in form_fields(lines, taken, labels):
        claim(kind, line_index, indexes)
    return findings
