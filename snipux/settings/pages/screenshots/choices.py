"""The page's two choices, and the stored keys they are made from.

`after_capture` is one of four, `instant_saves` says whether `instant`
copies or saves, and `copy_on_save` whether a save copies as well. The page
asks instead what happens after the selection, and whether the snip is then
copied, saved or both.
"""

from __future__ import annotations

FINISH, ANNOTATE, REVIEW = "finish", "annotate", "review"
COPY, SAVE, BOTH = "copy", "save", "both"


def read(after_capture: str, instant_saves: bool, copy_on_save: bool) -> tuple[str, str]:
    """(what happens next, how it finishes) as the stored keys have it."""
    saving = BOTH if copy_on_save else SAVE
    if after_capture == "edit":
        return ANNOTATE, COPY
    if after_capture == "save":
        return ANNOTATE, saving
    # The review window has none of these, so it shows what finishing right
    # away would do.
    step = REVIEW if after_capture == "review" else FINISH
    return step, (saving if instant_saves else COPY)


def after_capture(step: str, finish: str) -> str:
    if step == FINISH:
        return "instant"
    if step == REVIEW:
        return "review"
    return "edit" if finish == COPY else "save"
