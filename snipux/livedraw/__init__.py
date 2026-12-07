"""Drawing on the live screen, for showing something on a call or in a
recording.

Not a capture: no picture of the screen is taken, so the one-grab rule in
`CLAUDE.md` has nothing to say here. A clear window lies over each monitor,
the desktop shows through it as it is, live, and the marks are painted on
top. They are made by the same `marks`/`shapes` model a snip's are, and
nothing is ever written anywhere: when it ends, they are gone.

`ink` is the marks and how far each has faded, `brush` what the next is drawn
with, `canvas` one monitor's window and `session` all of them and the bar.
"""

from .session import LiveDrawing

__all__ = ["LiveDrawing"]
