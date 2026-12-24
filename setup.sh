#!/usr/bin/env bash
# Install what nikkoParse needs, all of it inside this folder.
set -euo pipefail
cd "$(dirname "$0")"

LITEPARSE_VERSION=2.26.0

fail() {
  echo "$1" >&2
  exit 1
}

command -v npm >/dev/null || fail "Node.js is missing. Install it from https://nodejs.org and run this again."
command -v python3 >/dev/null || fail "Python 3 is missing. Install 3.9 or later from https://python.org and run this again."
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || fail "Python 3.9 or later is needed. This is $(python3 --version)."

echo "Installing LiteParse $LITEPARSE_VERSION, which reads the PDFs..."
npm install --prefix . --no-save --no-package-lock --no-audit --no-fund --loglevel=error "@llamaindex/liteparse@$LITEPARSE_VERSION"
node_modules/.bin/lit --version >/dev/null || fail "LiteParse was installed but does not run. Try a newer version of Node.js."

echo "Installing the Python packages..."
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt

echo
echo "Done. Start nikkoParse with ./start.sh"
