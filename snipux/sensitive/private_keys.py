"""A private key, over the dozens of lines it runs to."""

from __future__ import annotations

from .words import RecognizedWord, free_indexes, line_height, line_rect


def private_key_blocks(lines: list[list[RecognizedWord]], taken):
    """Everything from a `-----BEGIN ... PRIVATE KEY-----` line down to its
    `-----END` line, or, when OCR lost the END line, down to the end of the
    column of lines beneath it. A private key is dozens of lines of base64
    no other rule would ever connect."""
    texts = [" ".join(word.text for word in line).upper() for line in lines]
    rects = [line_rect(line) for line in lines]
    order = sorted(range(len(lines)), key=lambda i: rects[i].top())
    for position, begin in enumerate(order):
        if "BEGIN" not in texts[begin] or "PRIVATE" not in texts[begin]:
            continue
        height = line_height(lines[begin])
        left_limit = rects[begin].left() - 6 * height
        bottom = rects[begin].bottom()
        for following in order[position + 1:]:
            rect = rects[following]
            if rect.left() < left_limit:
                continue
            if rect.top() - bottom > 1.5 * height:
                break
            bottom = max(bottom, rect.bottom())
            if "END" in texts[following] and "PRIVATE" in texts[following]:
                break
        for line_index in range(len(lines)):
            rect = rects[line_index]
            if rects[begin].top() <= rect.center().y() <= bottom and rect.left() >= left_limit:
                indexes = free_indexes(lines, line_index, taken)
                if indexes:
                    yield "private_key", line_index, indexes
