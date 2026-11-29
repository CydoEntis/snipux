"""Finding one of the user's word entries in a line, misreads and all."""

from __future__ import annotations

# How many characters of a word entry may be wrong before it stops counting
# as that entry: one per eight or so, rounded up, because OCR misreads
# roughly a character per word on small text (`Acme` as `Acrne`) and a
# phrase the user typed themselves should survive that.
_CUSTOM_WORD_ERRORS_PER = 8

# OCR splits and joins words unpredictably, so an entry of N words is looked
# for across N-1 to N+1 of them.
_CUSTOM_WORD_SLACK = 1

# Pairs OCR swaps for each other in screen fonts. Folded on both sides
# before comparing, because `m` read as `rn` is two edits by character count
# and one mistake in practice -- and raising the error budget to cover it
# would let genuinely different words through.
_CONFUSIONS = (("rn", "m"), ("cl", "d"), ("vv", "w"), ("nn", "m"),
               ("0", "o"), ("1", "l"), ("5", "s"), ("8", "b"), ("2", "z"))


def _fold_confusions(text: str) -> str:
    for pair, folded in _CONFUSIONS:
        text = text.replace(pair, folded)
    return text


def entry_runs(normalised: list[str], entry: tuple[str, ...], taken: set[int]):
    """Every stretch of words matching one word entry, misreads allowed."""
    wanted = _fold_confusions("".join(entry))
    budget = max(1, len(wanted) // _CUSTOM_WORD_ERRORS_PER)
    lengths = sorted(
        {n for n in range(len(entry) - _CUSTOM_WORD_SLACK, len(entry) + _CUSTOM_WORD_SLACK + 1) if n >= 1},
        reverse=True,
    )
    index = 0
    while index < len(normalised):
        matched = None
        for length in lengths:
            run = list(range(index, min(index + length, len(normalised))))
            if len(run) < length or any(i in taken for i in run):
                continue
            candidate = _fold_confusions("".join(normalised[i] for i in run))
            if _close_enough(candidate, wanted, budget):
                matched = run
                break
        if matched:
            yield matched
            index = matched[-1] + 1
        else:
            index += 1


def unspaced_runs(normalised: list[str], entry: tuple[str, ...], taken: set[int]):
    """Every stretch of words an entry in an unspaced script falls in.

    What OCR calls a word there is a whole phrase or a single character,
    never the user's own word, so the entry is looked for anywhere in the
    line and every word it touches is hidden. Exactly as typed: one wrong
    character of two or three is a different word in these scripts.
    """
    wanted = "".join(entry)
    line = "".join(normalised)
    owner = [index for index, text in enumerate(normalised) for _char in text]
    start = line.find(wanted)
    while start >= 0:
        run = sorted(set(owner[start:start + len(wanted)]))
        if not any(index in taken for index in run):
            yield run
        start = line.find(wanted, start + len(wanted))


def _close_enough(candidate: str, wanted: str, budget: int) -> bool:
    """Whether `candidate` is `wanted` with at most `budget` characters
    wrong -- the edit distance, stopped as soon as it cannot be met.

    Written out rather than imported: the standard library has no edit
    distance, and a screenshot tool has no business growing a dependency
    for twenty lines of loop (CLAUDE.md).
    """
    if candidate == wanted:
        return True
    if abs(len(candidate) - len(wanted)) > budget:
        return False
    previous = list(range(len(wanted) + 1))
    for i, letter in enumerate(candidate, start=1):
        current = [i]
        for j, other in enumerate(wanted, start=1):
            current.append(min(
                previous[j] + 1,
                current[j - 1] + 1,
                previous[j - 1] + (letter != other),
            ))
        if min(current) > budget:
            return False
        previous = current
    return previous[-1] <= budget
