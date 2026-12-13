#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
if [[ ! -x .venv/bin/python ]]; then
  echo "Create the isolated test environment first. See docs/development.md." >&2
  exit 1
fi

exec .venv/bin/python -m pytest "$@"

