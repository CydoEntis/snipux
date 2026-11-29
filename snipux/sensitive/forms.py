"""Values in boxes of their own, beside or beneath their label."""

from __future__ import annotations

from .labels import is_label_line, label_at
from .words import RecognizedWord, free_indexes, line_height, line_rect, normalise

# Form geometry, in multiples of the label's own text height -- a scale
# that holds at every zoom level and display density.
_BESIDE_MAX_GAP = 25.0      # label to the value in the box to its right

_BESIDE_ROW_SLOP = 0.6      # how far apart two centres on one row may be

_BELOW_MAX_GAP = 3.0        # label to the value in the box beneath it

_BELOW_LEFT_SLOP = 3.0      # the box may start a little left of its label

_BELOW_LEFT_REACH = 15.0    # ...or indented this far right of it


def form_fields(lines: list[list[RecognizedWord]], taken, labels=None):
    """Values in boxes beside or beneath a field label that OCR returned
    as a line of its own -- the shape of nearly every web form."""
    normalised = [[normalise(word.text) for word in line] for line in lines]
    is_label = [is_label_line(words, labels) for words in normalised]
    rects = [line_rect(line) for line in lines]

    for label_index, line in enumerate(lines):
        if not is_label[label_index]:
            continue
        label = rects[label_index]
        height = line_height(line)
        beside, below = None, None
        for index, rect in enumerate(rects):
            if index == label_index or is_label[index] or not free_indexes(lines, index, taken):
                continue
            if label_at([w for w in normalised[index] if w], 0, labels):
                continue
            if abs(rect.center().y() - label.center().y()) <= _BESIDE_ROW_SLOP * height:
                gap = rect.left() - label.right()
                if -0.5 * height <= gap <= _BESIDE_MAX_GAP * height and (beside is None or gap < beside[0]):
                    beside = (gap, index)
            gap = rect.top() - label.bottom()
            if (
                -0.3 * height <= gap <= _BELOW_MAX_GAP * height
                and label.left() - _BELOW_LEFT_SLOP * height <= rect.left() <= label.left() + _BELOW_LEFT_REACH * height
                and (below is None or gap < below[0])
            ):
                below = (gap, index)
        chosen = beside or below
        if chosen:
            value_index = chosen[1]
            yield "labelled", value_index, free_indexes(lines, value_index, taken)
