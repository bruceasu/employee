#!/usr/bin/env bash
set -e
cd -- "$(dirname -- "$0")"

if [ ! -x .venv/bin/python ]; then
    python3 -m venv .venv
fi
if ! .venv/bin/python -c "from importlib.util import find_spec; exit(0 if find_spec('dotenv') else 1)"; then
    .venv/bin/python -m pip install -r requirements.txt
fi

exec .venv/bin/python process_worker.py --local-defaults
