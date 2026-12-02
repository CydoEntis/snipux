"""Reading the QR codes in a picture of a screen.

Nothing else here reads them: Qt does not, and a package that does is a
dependency snipux has no other use for. A picture of a screen makes it a
small job. A code in one is flat and sharp, so three corners say where every
module is, and there is no camera's blur or perspective to undo.

`finder` finds the corners, `grid` reads the modules, `codewords` puts the
bytes in order, `reedsolomon` mends them and `message` says what they mean.
"""

from .reading import read_all

__all__ = ["read_all"]
