"""`python -m snipux.player.export.apart`: one export, asked for on stdin."""

import sys

from .writing import run

if __name__ == "__main__":
    sys.exit(run())
