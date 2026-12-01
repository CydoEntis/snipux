"""The clothesline's own measurements, in logical pixels, and its colours."""

from ..design import tokens

# The rope, as fractions of the screen's height.
ROPE_TOP = 0.2
ROPE_SAG = 0.05
ROPE_W = 3.0

# A card. The picture's height follows the screen's, between these two.
PICTURE_FRACTION = 0.27
PICTURE_MIN_H = 130
PICTURE_MAX_H = 420
PICTURE_MAX_RATIO = 1.45    # width over height; a wider picture is shorter
CARD_MIN_W = 190
CARD_PAD = 10
CAPTION_H = 34
CARD_RADIUS = 8
# Room around a card for it to hang at an angle and swing without being cut off.
SWING_ROOM = 24
PEG_W, PEG_H = 10, 30
PEG_OVERLAP = 12            # how far down the card the peg holds
GAP = 0
EDGE = 48                   # the line's first and last card, off the screen's edge

# The big view.
VIEW_MARGIN = 72
VIEW_GAP = 18
WORDS_MAX_W = 820

# The dark behind it all, lighter than the snip's: what is on the line is the
# thing to look at, but the desktop should still be there.
SCRIM = tokens.Surface.SCRIM
SCRIM_ALPHA = 0.8
ROPE = "#c9b48a"
ROPE_SHADE = "#8d7a56"
PEG = "#dcb877"
PEG_SHADE = "#a98343"
