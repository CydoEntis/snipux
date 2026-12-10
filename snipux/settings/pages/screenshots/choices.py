"""The page's two choices, and the stored keys they are made from.

`after_capture` is one of four, and `instant_saves` says whether `instant`
copies or saves. The page asks instead what happens after the selection, and
whether the snip is then copied or saved.
"""

from __future__ import annotations

FINISH, ANNOTATE, REVIEW = "finish", "annotate", "review"
COPY, SAVE = "copy", "save"


def read(after_capture: str, instant_saves: bool) -> tuple[str, str]:
    """(what happens next, copy or save) as the stored keys have it."""
    if after_capture == "edit":
        return ANNOTATE, COPY
    if after_capture == "save":
        return ANNOTATE, SAVE
    # The review window has neither, so it shows what finishing right away
    # would do.
    return (REVIEW if after_capture == "review" else FINISH), (SAVE if instant_saves else COPY)


def after_capture(step: str, finish: str) -> str:
    if step == FINISH:
        return "instant"
    if step == REVIEW:
        return "review"
    return "save" if finish == SAVE else "edit"
