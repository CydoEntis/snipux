"""The editor's own measurements. Logical pixels, all of it."""

# The same for the list and the grid: a strip that changes its width moves the
# picture beside it.
SIDEBAR_W = 264
SIDEBAR_PAD = 9
# A file in the list, and in the grid, two across. Both leave the scroll bar
# its room.
TILE_W = 238
GRID_TILE_W = 118
GRID_GAP = 4
# The page beside the strip is never narrower than this: below it the
# player's footer buttons run into each other.
PAGE_MIN_W = 776
WINDOW_MIN_H = 600
