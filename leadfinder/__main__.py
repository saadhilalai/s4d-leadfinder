"""Lets you run the tool with:  python -m leadfinder my-data/tracker.csv"""

import os
import sys

from .cli import main


def run() -> int:
    try:
        code = main()
        sys.stdout.flush()
    except BrokenPipeError:
        # The messages were cut off (for example by "| head"). The results
        # file and the summary file are already saved; just stop quietly.
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        return 1
    except KeyboardInterrupt:
        # Ctrl+C before the checks started or after they ended.
        print("\nStopped.", file=sys.stderr)
        return 130
    return code


if __name__ == "__main__":
    raise SystemExit(run())
