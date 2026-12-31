"""`python -m snipux.webui.studio NAME`: the helper, with nothing else loaded."""

import sys

from .helper import run

if __name__ == "__main__":
    sys.exit(run(sys.argv[1]))
