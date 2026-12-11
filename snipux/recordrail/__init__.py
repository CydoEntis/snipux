"""The record rail: what sits under a region that is about to be recorded,
and the menus off it.

Views only. `app/recorder` decides what each button means and what the menus
offer.
"""

from .menus import Choice, choice_menu
from .rail import RecordRail

__all__ = ["Choice", "RecordRail", "choice_menu"]
