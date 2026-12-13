"""Whether Snipux Pro is in force at all.

Off until launch. While it is off every feature is unlocked, nothing says
"Pro" anywhere, Settings has no Pro page and no licence request is ever
made: Snipux behaves exactly as it did before `pro/` existed.
"""

from __future__ import annotations

import os

# The launch switch: True is the one change that starts asking for a key.
ENFORCED = False

# For trying the locked side before launch: SNIPUX_PRO_ENFORCE=1.
ENFORCE_VARIABLE = "SNIPUX_PRO_ENFORCE"


def is_enforced() -> bool:
    """Read every time, so a test can turn it on and off again."""
    return ENFORCED or os.environ.get(ENFORCE_VARIABLE) == "1"
