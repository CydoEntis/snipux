"""The recents' measurements, in logical pixels, and their colours and words."""

from ..i18n import tr

# The line, drawn for a screen this wide and scaled to the one it is on.
DESIGN_W = 1440
LINE_CARD_W = 480
LINE_STEP = 548
LINE_LEAD = 64              # the first card, off the screen's left edge
LINE_CARD_MIN_W = 260
LINE_CARD_MAX_W = 720
LINE_TOP = 150              # the rope's ends, below the top of the screen
LINE_TOP_SHARE = 0.18       # ...or this much of a short one
LINE_ROOM = 0.52            # of the screen's height, the most a card may take
ROPE_W = 3.0
ROPE_SAG = 26
# How far down each peg is, and how its card hangs, one after another.
PEG_DROPS = (0, 10, 4, 14)
TILTS = (-1.6, 1.1, -0.6, 1.8)
PEG_DROP = 22               # the first peg, below the rope's ends
PEG_W, PEG_H = 14, 34
PEG_ABOVE = 22              # how far a peg stands up from its card's top
CARD_BELOW_ROPE = 10        # a card's top, below where its peg meets the rope
SWING_ROOM = 24             # room round a hung card for it to tilt in
GLIDE_MS = 240
ARROW = 44
ARROW_EDGE = 20

# A card: a frame round a 16:10 picture, and a line of text under it.
CARD_PAD = 8
CARD_RADIUS = 10
THUMB_RADIUS = 6
THUMB_RATIO = 16 / 10
FOOTER_H = 34
SHADOW = 10                 # room round a card that is not hung, for its shadow
PILL_BUTTON = 28
PILL_ICON = 15
PILL_IN = 8                 # off the picture's top right corner
PICK_MARK = 24

# The grid.
GRID_MIN_W = 250
GRID_GAP = 18
GRID_SIDE = 48
GRID_TOP = 70               # under the top bar
GRID_BOTTOM = 90            # past the last card, clear of the hint
GRID_HEADING_H = 50         # a heading with the room round it
CHIPS_TOP = 14
CHIP_H = 30

# The stack.
STACK_W = 320
STACK_EDGE = 8              # off the screen's edges
STACK_PAD = 14
STACK_GAP = 6
STACK_CARD_PAD = 3          # round a card, for its ring
STACK_HEAD_H, STACK_FOOT_H = 48, 36

# The top bar, the toast, the hint.
BAR_TOP = 18
SEARCH_W, SEARCH_H = 320, 32
TOAST_BOTTOM = 64
TOAST_ABOVE_PICKED = 118
TOAST_TOP = 82              # under the top bar
TOAST_SIDE = 24
TOAST_MS = 1800
HINT_BOTTOM = 16

# The preview and the pages made of several.
PREVIEW_MAX_W = 980
PREVIEW_SHARE = 0.82
PREVIEW_MIN_W = 640         # what its row of buttons needs
PREVIEW_POP_MS = 140
VIEW_MARGIN = 72
VIEW_GAP = 18

EMPTY = tr("Nothing here yet. What you copy or save with Snipux shows up here.")
READING = tr("Reading your recents…")
STACK_HINT = "    ".join((tr("Type to search"), tr("Ctrl+click to join"), tr("Esc close")))

# The dark behind it all.
SCRIM = "#060709"
SCRIM_ALPHA = 0.55
PREVIEW_ALPHA = 0.8
# The desktop beside the stack stays as it is. One step off clear, because
# Windows lets a click through a pixel that is wholly see-through.
STACK_SCRIM_ALPHA = 1 / 255

PANEL = "#1c1e22"
WELL = "#111316"            # the search field, the view switch, the hint
PICTURE_BG = "#111111"
HOVER = "#2a2d33"
CHOSEN = "#34373d"
BUTTON_BG = "#24282e"
BUTTON_HOVER = "#2e333a"
TEXT = "#e8eaed"
TEXT_SOFT = "#c9ced4"
TEXT_ICON = "#b9bec6"
TEXT_MUTED = "#8a9099"
TEXT_QUIET = "#9ca2ab"
KEY_EDGE = "#343941"
MULTI = "#7cc4fa"
ROPE = "#c9a56b"
PEG = "#d9b676"
PEG_SHADE = "#a98a52"
