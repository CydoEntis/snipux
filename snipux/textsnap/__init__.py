"""Snap a highlighter sweep to the lines of text under it.

A hand-drawn highlight wanders: it starts a letter late, rides up over the
line above and stops short of the last word. This finds the lines of text a
sweep crossed and gives back one clean band per line, fitted to the words,
so the highlight reads the way a text editor's selection does.

It reads pixels, not words. The image is one already held in memory -- the
frozen frame on the overlay, the snip in the review window -- so this is
the same on every platform, needs no text recognition, and asks the OS for
nothing (CLAUDE.md's one rule). What it recognises is *ink on a flat
background*: a pixel far enough from the most common grey under the sweep.
Over a photo or a gradient there is no flat background, and it returns
nothing, which leaves the sweep as drawn.

Two gestures cross several lines, and both are read:

- **One swipe per line**, back and forth. Each line gets the words its own
  swipe covered.
- **One diagonal drag** from a word on one line to a word on a later one,
  read the way an editor reads a drag selection: the top line from the word
  the drag is at to the end of the line, every line between whole, the
  bottom line from its start to the word the drag is at. It is told apart
  from a swipe per line by how it covers the lines: a drag enters them in
  order, top down or bottom up, and each line's stretch carries on from the
  last one's instead of doubling back over it.

**Coordinates.** Everything here is in the pixel space of the image handed
in -- the stroke, its width, and the bands that come back. Converting a mark
into that space and back out is the caller's job (`marks.snap_to_text`).
"""

from .bands import text_bands

__all__ = ["text_bands"]
