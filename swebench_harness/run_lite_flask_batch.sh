#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -P "$SCRIPT_DIR/.." && pwd)"
CONFIG_PATH="${LLM_TTY_SWEBENCH_CONFIG:-$SCRIPT_DIR/configs/lite-flask.yaml}"

if [[ -n "${LLM_TTY_SWEBENCH_PYTHON:-}" ]]; then
  PYTHON_BIN="$LLM_TTY_SWEBENCH_PYTHON"
elif [[ -x "$PROJECT_ROOT/.venv-swebench-e2e/bin/python" ]]; then
  PYTHON_BIN="$PROJECT_ROOT/.venv-swebench-e2e/bin/python"
else
  PYTHON_BIN="python3"
fi

exec "$PYTHON_BIN" "$SCRIPT_DIR/run_batch.py" --config "$CONFIG_PATH" "$@"
