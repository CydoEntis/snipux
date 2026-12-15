"""What a lesson is made of. No widgets: the words, and what each step's
picture acts out."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping

# What a step's Try it starts. `page:` opens that page of Settings; the rest
# are what `app` knows how to start.
SNIP, RECORD, EDITOR = "snip", "record", "editor"
TOOLS = ("measure", "draw", "steps", "text")
PAGE_PREFIX = "page:"

# The shortcut jobs a lesson can show the keys of, as `bound_keys` finds them.
SNIP_KEYS, RECORD_KEYS, DRAW_KEYS, REPLAY_KEYS, TEXT_KEYS = (
    "snip", "record", "draw", "replay", "text",
)


@dataclass(frozen=True)
class Scene:
    """What the picture above a step acts out, with a pointer doing it.

    `kind` is the screen it shows (`lessons.stage.scenes` has one painter
    for each); `target` is the control the pointer goes to and presses;
    `effect` is what happens on the picture once it has.
    """

    kind: str
    target: str = ""
    effect: str = ""


@dataclass(frozen=True)
class Step:
    title: str
    text: str
    scene: Scene
    keys: tuple[str, ...] = ()      # key caps under the words: ("Ctrl", "Alt", "S")
    action: str = ""                # what Try it starts here, or nothing


@dataclass(frozen=True)
class Lesson:
    identifier: str
    icon: str
    title: str
    summary: str
    steps: Callable[[Mapping[str, str | None]], list[Step]]

