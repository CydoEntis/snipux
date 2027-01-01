"""How far the page moved between two frames, or that this cannot be told."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .agreement import Overlap, agreement_at, fixed_cells
from .candidates import OffsetSearch
from .signature import FrameSignature
from .standing import Bands, standing_cells, unmoved_bands

# The share of what is compared that must agree for an offset to be believed;
# the rest may be a video. A wrong offset gets a few hundredths by chance.
_MIN_SHARE = 0.2
# And after what so few cells might be off by.
_MIN_TRUSTED = 0.1
# What a page at rest gets, and one caught between two pixels never does.
AT_REST = 0.6
# And this much of it the very same.
_IDENTICAL_AT_REST = 0.6
# And of it all, how much must lie in one stretch that agrees throughout, and
# in how many places something may not.
_MIN_RUN = 0.25
_MAX_STRETCHES = 3
# How much worse the next best offset must be.
_CLEAR_MARGIN = 0.1
# And by how much more for every bit of the page that does not agree.
_DOUBT = 1.5
# What `Fit.is_sure` asks for.
_SURE, _SURE_RUN = 0.9, 0.3
# Nearer than this, two offsets fit equally well, and only speed can tell.
_EQUAL = 0.03
# How much better a frame has to fit for having been caught between two pixels;
# blurred, anything fits a little better.
_CLEARLY_BETTER = 0.05
# And how much more has to be the very same, as a share.
_CLEARLY_MORE = 0.05
# Below this share of changed content the page has not moved: a caret, a
# clock, a loading spinner.
_STILL_SHARE = 0.01
# What the move explains has to be a fair part of what there is, or a ticker
# running inside a page that stands still would be taken for the page.
_MIN_EXPLAINED = 0.15
# Either side of a candidate, to the exact row.
_REFINED_BY = 2
# How many candidates are fitted for how well they agree, and for how well
# their edges line up, which a video in view spoils less.
_BY_CONTENT, _BY_EDGES = 4, 3
# Offsets this near each other are one answer measured twice.
_SAME_PEAK = 6


class Verdict(Enum):
    STILL = "still"
    MOVED = "moved"
    AMBIGUOUS = "ambiguous"
    LOST = "lost"


@dataclass(frozen=True)
class Offset:
    """`rows` the page moved up between the frames, in physical pixels; 0
    unless `verdict` is MOVED. `is_sure` where it fits far better than a page
    of rows that look alike would somewhere else."""

    verdict: Verdict
    rows: int = 0
    is_sure: bool = True


def find_offset(
    earlier: FrameSignature,
    later: FrameSignature,
    expected: int | None = None,
    furniture: int = 0,
) -> Offset:
    """How far the page moved from `earlier` to `later`.

    `expected` settles a choice between offsets that fit equally well, which a
    list of identical rows gives. `furniture` is what earlier joins showed
    stays put while the page moves, as a fine-grid mask: a frame where only
    that has not changed has not stood still.
    """
    fixed = fixed_cells(earlier.fine, later.fine)
    content = later.fine.texture | earlier.fine.texture
    total = (content & ~furniture).bit_count()
    unchanged = (fixed & ~furniture).bit_count()
    if total - unchanged <= _STILL_SHARE * total:
        return Offset(Verdict.STILL)
    chosen = _choose(_fits(earlier, later), expected)
    if chosen is not None:
        return chosen
    if unchanged >= total / 2 and _has_stood_still(earlier, later):
        return Offset(Verdict.STILL)
    return Offset(Verdict.LOST)


def _has_stood_still(earlier: FrameSignature, later: FrameSignature) -> bool:
    """Whether what changed is in a place or two, and the rest where it was.
    A list that jumped looks the same but for a label in every row."""
    fit = fit_near(earlier, later, 0, standing=0, reach=0)
    return fit is not None and fit.believable


@dataclass(frozen=True)
class Fit:
    """An offset and how well it holds up, from 0 to 1."""

    rows: int
    share: float
    trusted: float
    # Whether it may be taken, or only stands against another being taken.
    believable: bool
    # Whether most of it is the very same.
    at_rest: bool
    # The share of it in one stretch that is the very same throughout, and in
    # how many places something is not.
    exact_run: float
    changes: int

    @property
    def is_sure(self) -> bool:
        """Right all over, or all over but for one thing that changes by
        itself, such as a video. Rows of another part of the same list are
        wrong a little in many places."""
        return self.share >= _SURE or (
            self.changes <= 1 and self.exact_run >= _SURE_RUN
        )

    @property
    def margin(self) -> float:
        """How much worse the next best has to be. A page at rest agrees all
        over but for what changes by itself, and the more of that there is,
        the more likely it is only another row of the same list."""
        if not self.at_rest:
            return _CLEAR_MARGIN
        return max(_CLEAR_MARGIN, _DOUBT * (1 - self.share))


def fit_near(
    earlier: FrameSignature,
    later: FrameSignature,
    offset: int,
    standing: int,
    reach: int = _REFINED_BY,
) -> Fit | None:
    """The best fit within `reach` rows of `offset`, or None where none of
    them fits at all."""
    limit = later.rows - 1
    near = range(max(offset - reach, -limit), min(offset + reach, limit) + 1)
    exact = max(
        (agreement_at(earlier, later, each, standing) for each in near),
        key=lambda each: each.mean,
        default=None,
    )
    if exact is None:
        return None
    overlap = Overlap(earlier, later, exact.offset, standing)
    patches = overlap.patches()
    share = patches.agreeing_share
    if share < _MIN_SHARE:
        return None
    at_rest = overlap.identical_share >= _IDENTICAL_AT_REST
    believable = (
        patches.longest_run >= _MIN_RUN
        and patches.wrong_stretches(at_rest) <= _MAX_STRETCHES
    )
    return Fit(
        exact.offset, share, exact.trusted(share), believable, at_rest,
        patches.exact_run, patches.wrong_stretches(at_rest=True),
    )


def _fits(earlier: FrameSignature, later: FrameSignature) -> list[Fit]:
    """The candidates that fit, each at its exact row, best first."""
    bands = unmoved_bands(earlier, later)
    standing = standing_cells(earlier, later, bands)
    found: list[Fit] = []
    for offset in _worth_fitting(earlier, later, bands, standing):
        fit = fit_near(earlier, later, offset, standing)
        if fit is not None and _explains(earlier, later, fit.rows):
            found.append(fit)
    found.sort(key=_by_trust, reverse=True)
    if found:
        found[0] = settled(earlier, later, found[0], standing)
    return _one_a_peak(found)


def _by_trust(fit: Fit) -> tuple[float, float]:
    return fit.trusted, fit.share


def settled(
    earlier: FrameSignature, later: FrameSignature, fit: Fit, standing: int
) -> Fit:
    """`fit`, put right where too little of it agrees to be sure of the row:
    a video in view, or a frame caught halfway through a smooth scroll."""
    if fit.share >= AT_REST:
        return fit
    row = _row_of_identical(earlier, later, fit.rows, standing)
    if row is not None:
        exact = fit_near(earlier, later, row, standing, reach=0)
        return exact if exact and exact.trusted >= fit.trusted - _EQUAL else fit
    return _fit_between(earlier, later, fit, standing)


def _row_of_identical(
    earlier: FrameSignature, later: FrameSignature, offset: int, standing: int
) -> int | None:
    """The row near `offset` where much more is the very same than either
    side of it, if there is one."""
    limit = later.rows - 1
    near = range(
        max(offset - _REFINED_BY, -limit), min(offset + _REFINED_BY, limit) + 1
    )
    shares = sorted(
        (Overlap(earlier, later, each, standing).identical_share, each) for each in near
    )
    best, second = shares[-1], shares[-2] if len(shares) > 1 else (0.0, 0)
    return best[1] if best[0] > second[0] + _CLEARLY_MORE else None


def _fit_between(
    earlier: FrameSignature, later: FrameSignature, fit: Fit, standing: int
) -> Fit:
    """`fit`, or a better one found by supposing that one of the two frames
    was caught between two pixels of a smooth scroll."""
    caught = (
        fit_near(earlier.softened, later, fit.rows, standing),
        fit_near(earlier, later.softened, fit.rows, standing),
    )
    better = (
        each
        for each in caught
        if each
        and each.share >= AT_REST
        and each.trusted > fit.trusted + _CLEARLY_BETTER
    )
    return max(better, key=_by_trust, default=fit)


def _worth_fitting(
    earlier: FrameSignature, later: FrameSignature, bands: Bands, standing: int
) -> list[int]:
    """The few candidates worth fitting: those whose edges lined up best, and
    those whose content does."""
    likely = OffsetSearch(earlier, later, bands).best()
    by_content = sorted(
        (agreement_at(earlier, later, each, standing) for each in likely),
        key=lambda each: each.trusted(each.mean),
        reverse=True,
    )
    contents = [each.offset for each in by_content[:_BY_CONTENT]]
    return list(dict.fromkeys([*contents, *likely[:_BY_EDGES]]))


def _one_a_peak(found: list[Fit]) -> list[Fit]:
    """`found`, best first, without those on the slope of a better one."""
    peaks: list[Fit] = []
    for fit in found:
        if all(abs(fit.rows - peak.rows) > _SAME_PEAK for peak in peaks):
            peaks.append(fit)
    return peaks


def _explains(earlier: FrameSignature, later: FrameSignature, offset: int) -> bool:
    """Whether the move accounts for enough of what is in view, counting what
    has not changed: a ticker's does not, and a list's does."""
    overlay = Overlap(earlier, later, offset, 0)
    agreeing = overlay.agreeing().bit_count()
    return agreeing >= _MIN_EXPLAINED * overlay.compared.bit_count()


def _choose(found: list[Fit], expected: int | None) -> Offset | None:
    if not found or found[0].trusted < _MIN_TRUSTED or not found[0].believable:
        return None
    best = found[0]
    rivals = [each for each in found[1:] if each.trusted > best.trusted - best.margin]
    if not rivals:
        return Offset(Verdict.MOVED, best.rows, best.is_sure)
    equal = all(best.share - each.share <= _EQUAL for each in rivals)
    if expected is None or not equal:
        return Offset(Verdict.AMBIGUOUS)
    return _nearest_expected([best, *rivals], expected)


def _nearest_expected(choices: list[Fit], expected: int) -> Offset:
    """The choice recent speed points at, if it points at one of them
    clearly."""
    by_gap = sorted(choices, key=lambda each: abs(each.rows - expected))
    nearest, next_nearest = (abs(each.rows - expected) for each in by_gap[:2])
    if nearest * 4 < next_nearest:
        return Offset(Verdict.MOVED, by_gap[0].rows, by_gap[0].is_sure)
    return Offset(Verdict.AMBIGUOUS)
