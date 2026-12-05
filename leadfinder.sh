#!/bin/bash
# Runs S4D Lead Finder. See RUN.md.
#
#   ./leadfinder.sh my-data/tracker.csv     check the businesses in a CSV
#   ./leadfinder.sh --demo                  try it offline on the sample list
#   ./leadfinder.sh --help                  all the options
#
# The first time, it sets up its own private Python setup in the .venv
# folder (this needs the internet once and takes a minute or two).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="$HERE/.venv"

if ! command -v python3 >/dev/null 2>&1; then
    echo "Python 3 is not installed. Install it from https://www.python.org/downloads/ and try again." >&2
    exit 1
fi
NEW_ENOUGH="$(python3 -c 'import sys; print(sys.version_info >= (3, 9))' 2>/dev/null || true)"
if [ -z "$NEW_ENOUGH" ]; then
    echo "Python 3 didn't start. If a window asked to install the \"command line developer tools\"," >&2
    echo "click Install, wait until it finishes, then run this again." >&2
    echo "(Or install Python from https://www.python.org/downloads/.)" >&2
    exit 1
fi
if [ "$NEW_ENOUGH" != "True" ]; then
    echo "This tool needs Python 3.9 or newer (you have $(python3 --version 2>&1))." >&2
    echo "Install a newer one from https://www.python.org/downloads/ and try again." >&2
    exit 1
fi

if [ ! -x "$VENV/bin/python" ]; then
    echo "First run: setting things up (one time only, about a minute)..."
    python3 -m venv "$VENV"
fi
if [ ! -f "$VENV/.installed" ] || [ "$HERE/requirements.txt" -nt "$VENV/.installed" ]; then
    if ! "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check -r "$HERE/requirements.txt"; then
        echo "" >&2
        echo "Couldn't download the parts this tool needs. Check the internet connection and run it again." >&2
        echo "If it keeps failing, delete the .venv folder inside $HERE and try once more." >&2
        exit 1
    fi
    touch "$VENV/.installed"
fi

export PYTHONPATH="$HERE${PYTHONPATH:+:$PYTHONPATH}"
exec "$VENV/bin/python" -m leadfinder "$@"
