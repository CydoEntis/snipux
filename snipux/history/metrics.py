"""The clothesline's and the stack's measurements, in logical pixels, and their
colours and words."""

from ..design import tokens
from ..i18n import tr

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
# The buttons on the one that is pointed at. Three fit in the narrowest card,
# and one fits in the lowest.
BUTTON = 48
BUTTON_ICON = 24
BUTTON_GAP = 10
FACE_MIN_H = 64
HELD_DIM = 0.4              # how dark its picture goes under them
# Room around a card for it to hang at an angle and swing without being cut off.
SWING_ROOM = 24
PEG_W, PEG_H = 10, 30
PEG_OVERLAP = 12            # how far down the card the peg holds
GAP = 0
EDGE = 48                   # the line's first and last card, off the screen's edge

# The stack.
STACK_W = 320
STACK_EDGE = 8              # off the screen's edges
STACK_PAD = 14
STACK_GAP = 10
STACK_HEAD_H, STACK_FOOT_H = 48, 36
STACK_PICTURE_MAX_H = 190
# Only there to be clicked on: the desktop beside the stack stays easy to see.
STACK_SCRIM_ALPHA = 0.25

# The big view.
VIEW_MARGIN = 72
VIEW_GAP = 18
WORDS_MAX_W = 820

# The search box, and the mark that says a card is picked.
SEARCH_W, SEARCH_H = 300, 34
SEARCH_TOP = 28
PICK_MARK = 30
PICK_IN = 6                 # off the picture's corner

EMPTY = tr("Nothing here yet. What you copy or save with Snipux shows up here.")
READING = tr("Reading your recents…")
HINT = "    ".join((
    tr("Click to look"), tr("Type to search"), tr("Ctrl+click to join"),
    tr("Drag out to share"), tr("Esc close"),
))

STACK_HINT = "    ".join((tr("Type to search"), tr("Ctrl+click to join"), tr("Esc close")))

# The dark behind it all, lighter than the snip's: what is on the line is the
# thing to look at, but the desktop should still be there.
SCRIM = tokens.Surface.SCRIM
SCRIM_ALPHA = 0.8
ROPE = "#c9b48a"
ROPE_SHADE = "#8d7a56"
PEG = "#dcb877"
PEG_SHADE = "#a98343"
