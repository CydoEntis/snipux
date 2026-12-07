"""snipux in other languages.

Every piece of text a user sees goes through `tr`, or `ntr` when it counts
something. The English is the key, so code reads as it always did, and a
language without an entry shows the English. `qt.install_qt_translator`
gives Qt's own words (dialog buttons, the file chooser) the same language.
docs/TRANSLATIONS.md says how to correct a translation or add a language.
"""

from .catalog import language, ntr, set_language, tr
from .languages import ENGLISH, LANGUAGES, SYSTEM, TRANSLATED

__all__ = [
    "ENGLISH", "LANGUAGES", "SYSTEM", "TRANSLATED",
    "language", "ntr", "set_language", "tr",
]
