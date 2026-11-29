"""The panel's own measurements. Logical pixels."""

from ..winchrome import SCROLLBAR_W

PANEL_W = 340
EDGE_GAP = 10           # between the panel and the screen's work-area edge
PAD = 14
CARD_GAP = 10
CARD_PAD = 8
PREVIEW_MAX_H = 190
# The room inside a card, less the scrollbar (and its margin) whether or not
# it is showing: sized without it, every card was wider than the viewport as
# soon as the list was long enough to scroll.
PREVIEW_W = PANEL_W - 2 * PAD - (SCROLLBAR_W + 2) - 2 * CARD_PAD - 2
TEXT_PREVIEW_LINES = 6
