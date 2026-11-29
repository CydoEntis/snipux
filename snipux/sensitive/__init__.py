"""Find sensitive values in recognised text, and say where they are.

Pure text work: words come in with their boxes, findings go out with
theirs. No OCR, no platform code and no widgets live here, so every rule
can be exercised headless against the strings real OCR actually produces.

**Everything is judged for position, not spelling.** OCR misreads screen
text in consistent ways -- `gmail` as `gmall`, `9` as `g`, `I` as `l`, a
space dropped into the middle of a key, `API_KEY` split at its underscore
-- and none of that matters, because the only thing a caller does with a
finding is cover it. So the rules are deliberately tolerant: a box over
something that was not sensitive costs the user one click to remove, and a
missed value costs them the value.

Three kinds of rule, run in this order:

1. **Shape** -- a value recognised by what it looks like: an email, a card
   number that passes Luhn, an IBAN that passes mod-97, a key with a
   service's prefix, a long random token.
2. **Label, same line** -- a value recognised by what it is called:
   `API_KEY=...`, `password: hunter2`, `CVV 123`, `Date of birth: 1990-01-02`.
   A password has no shape at all, so a label is the only way one is found.
3. **Label, nearby line** -- a web form, where OCR returns every label as
   a line of its own and the value sits in a box beside or beneath it.
   Rects are what connect the two.

On top of all three, a user can supply their own **words**, **labels** and
**patterns** -- the things only they know are sensitive: an employer, an
address, their company's own `Employee ID` field. They are matched the same
tolerant way, and a word entry survives OCR misreading a character or two of
it.

Labels match the words *inside* a name -- `OPENAI_API_KEY`, `MY_APP_SECRET`
and `stripe-token` all carry one -- because nobody can know what a variable
will be called. What no rule can do is find a short password with no label
anywhere near it: `hunter22` alone in a paragraph is indistinguishable from
an ordinary word.

**Coordinates.** Every rect here is in the pixel space of the image that
was recognised, and nothing in this package converts it. The caller knows
how that image relates to what is on screen; this package does not.
"""

from .custom import CustomList, custom_list, is_blank_entry
from .finder import find_sensitive
from .scripts import is_dense_entry
from .words import Finding, RecognitionFailed, RecognizedWord

__all__ = [
    "CustomList",
    "Finding",
    "RecognitionFailed",
    "RecognizedWord",
    "custom_list",
    "find_sensitive",
    "is_blank_entry",
    "is_dense_entry",
]
