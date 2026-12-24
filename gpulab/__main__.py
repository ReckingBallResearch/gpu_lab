"""`python -m gpulab`, for when the `gpulab` command isn't on the path."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
