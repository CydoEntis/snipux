"""Where Snipux Pro is sold, and which product a key must be for.

PLACEHOLDERS, all three, to be filled in at launch (docs/design/pro-licensing.md).
With the ids at 0 no key matches, so a build shipped with them unfilled and
the switch on rejects every key rather than accepting any product's.
"""

from __future__ import annotations

# Lemon Squeezy: Settings -> Stores shows the store's id, and the product's
# page its id. A key's answer carries both in `meta`, and a key for anything
# else -- another product of the same store included -- is refused.
STORE_ID = 0
PRODUCT_ID = 0

# Where Buy Pro goes: the product's checkout or its page. A placeholder
# until there is one.
STORE_URL = "https://github.com/CydoEntis/snipux"
