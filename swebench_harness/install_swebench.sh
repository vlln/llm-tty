#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -P "$SCRIPT_DIR/.." && pwd)"

if ! command -v uv >/dev/null 2>&1; then
  echo "uv is required to install the official swebench package" >&2
  exit 1
fi

uv venv "$PROJECT_ROOT/.venv-swebench"
uv pip install --python "$PROJECT_ROOT/.venv-swebench/bin/python" swebench

echo "Installed swebench into $PROJECT_ROOT/.venv-swebench"
