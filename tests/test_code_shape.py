"""Files and functions stay small. What was too long when the limits came in
is in the baseline, and may only shrink."""

from __future__ import annotations

from tests import code_shape


def test_nothing_new_is_too_long():
    known = code_shape.baseline()
    worse = {
        name: f"{lines} lines, {'was ' + str(known[name]) if name in known else 'new'}"
        for name, lines in code_shape.oversized().items()
        if lines > known.get(name, 0)
    }

    assert not worse, "Split these up (docs/CODE-STANDARDS.md, Size and shape)"


def test_the_baseline_names_only_what_is_still_too_long():
    over = code_shape.oversized()
    stale = [name for name in code_shape.baseline() if name not in over]

    assert not stale, "Shorter now: run `python -m tests.code_shape`"
