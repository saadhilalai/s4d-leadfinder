#!/bin/bash
# Runs the automatic tests (saved web pages and DNS answers only: the
# tests never use the internet). Uses the same .venv as leadfinder.sh.
#
#   ./run-tests.sh          run every test
#   ./run-tests.sh -k spf   only the tests with "spf" in their name
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="$HERE/.venv"

if [ ! -x "$VENV/bin/python" ]; then
    echo "Setting things up (one time only)..."
    python3 -m venv "$VENV"
fi
if [ ! -f "$VENV/.installed-dev" ] || [ "$HERE/requirements-dev.txt" -nt "$VENV/.installed-dev" ] \
        || [ "$HERE/requirements.txt" -nt "$VENV/.installed-dev" ]; then
    "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check -r "$HERE/requirements-dev.txt"
    touch "$VENV/.installed" "$VENV/.installed-dev"
fi

cd "$HERE"
exec "$VENV/bin/python" -m pytest "$@"
