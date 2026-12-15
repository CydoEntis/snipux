"""Short lessons on the features past the everyday ones the tour shows.

Settings' Help page lists them. Each step is a few words and a picture that
acts the step out: a pointer working the app's real bars and menus, drawn
from the widgets themselves (`stage`), so the picture is always the app as
it is, in the user's language and accent. Try it hands the step's `action`
back for `app` to start the real thing.

The lessons themselves are in `topics`, imported from there: they draw on
the tour, and the app must start without loading any window (`app` asks
`model` alone, for what Try it can start).
"""

from .model import Lesson, Scene, Step

__all__ = ["Lesson", "Scene", "Step"]
