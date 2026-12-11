"""The timeline's sizes and colours, from the redesign's handoff. Logical
pixels."""

from __future__ import annotations

# Each row: from the top, and how tall.
RULER = (0, 16)
VIDEO = (20, 44)
EFFECTS = (70, 20)
# Each audio track is a row of this height, this far below the last.
AUDIO_TOP = 96
AUDIO_H = 34
AUDIO_STEP = 40

TAB_W = 8                  # the grab tabs at the trim's two ends
TAB_HIT = 14
SEGMENT_GRAB = 7           # either side of an end of an effect
FILM_CELLS = 12

LIME = "#b6e34d"
TAB_GRIP = "#12160a"
FILM_CELL = "#1f2227"
FILM_SEAM = "#000000"
DIM = "#111215"            # over what the trim leaves out, at 72%
RULER_FG = "#6f747c"
PLAYHEAD = "#f4f4f5"
PLAYHEAD_FG = "#111215"
EMPTY_FG = "#6f747c"
AUDIO = "#5ad1e6"
AUDIO_MUTED = "#6f747c"
CUT = "#ff6b5e"
PENDING = "#ffb454"
