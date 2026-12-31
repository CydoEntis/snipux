"""The small windows that say one thing: how an update is going, what a
locked feature is part of, and a question."""

from __future__ import annotations

from .chrome import frame, offered
from .drawing import answers, draws

_ASK = "winchrome.asking.AskBox"


@draws("app.updating.window.UpdateWindow")
def update(widget, mirror) -> dict:
    fraction = widget.bar.fraction
    return {
        **frame(widget, mirror),
        "kind": "update",
        "says": widget.heading.text(), "more": widget.detail.text(),
        "working": not widget.bar.isHidden(),
        "percent": None if fraction is None else round(fraction * 100, 1),
        "buttons": offered(
            (widget.close_footer_button, widget.cancel_button, widget.offer_button), mirror
        ),
    }


@draws("pro.card.LockedCard")
def locked(widget, mirror) -> dict:
    return {
        **frame(widget, mirror),
        "kind": "locked",
        "says": widget.heading.text(), "more": widget.detail.text(),
        "buttons": offered((widget.key_button, widget.buy_button), mirror),
    }


@draws(_ASK)
def question(widget, mirror) -> dict:
    return {
        "kind": "ask", "tone": widget.tone,
        "says": widget.heading.text(), "more": widget.words.text(),
        "buttons": offered(widget.buttons, mirror),
    }


@answers("fit", _ASK)
def fit(widget, height: int) -> None:
    widget.fit(height)
