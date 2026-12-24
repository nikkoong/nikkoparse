#!/usr/bin/env bash
# Start nikkoParse and open it in the browser. Takes the options of app.py,
# such as --port 5002 or --no-browser.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
  echo "Run ./setup.sh first." >&2
  exit 1
fi
exec .venv/bin/python app.py "$@"
