#!/usr/bin/env bash
set -e
cd -- "$(dirname -- "$0")"

if [ ! -f node_modules/@earendil-works/pi-agent-core/package.json ]; then
    npm install --ignore-scripts
fi

exec npm start -- worker --local-defaults "$@"
