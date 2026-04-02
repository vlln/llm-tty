#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
PRESET_FILE="${SCRIPT_DIR}/presets/light-10.txt"

DEFAULT_REPEATS="${LLM_TTY_EXPERIMENT_REPEATS:-3}"
PYTHON_BIN="${LLM_TTY_EXPERIMENT_PYTHON:-}"

if [[ -z "${PYTHON_BIN}" && -n "${VIRTUAL_ENV:-}" && -x "${VIRTUAL_ENV}/bin/python" ]]; then
  PYTHON_BIN="${VIRTUAL_ENV}/bin/python"
fi

if [[ -z "${PYTHON_BIN}" ]]; then
  for candidate in \
    "${PROJECT_ROOT}/.venv/bin/python" \
    "${PROJECT_ROOT}/venv/bin/python" \
    "${PROJECT_ROOT}"/.venv*/bin/python
  do
    if [[ -x "${candidate}" ]]; then
      PYTHON_BIN="${candidate}"
      break
    fi
  done
fi

if [[ -z "${PYTHON_BIN}" ]]; then
  PYTHON_BIN="python3"
fi

if ! "${PYTHON_BIN}" - <<'PY' >/dev/null 2>&1
import importlib.util
raise SystemExit(0 if importlib.util.find_spec("swebench") is not None else 1)
PY
then
  echo "official \`swebench\` package is not installed in interpreter: ${PYTHON_BIN}" >&2
  echo "Set LLM_TTY_EXPERIMENT_PYTHON if you want to force a specific project venv." >&2
  exit 2
fi

exec "${PYTHON_BIN}" "${SCRIPT_DIR}/run_experiment.py" \
  --instances-file "${PRESET_FILE}" \
  --repeats "${DEFAULT_REPEATS}" \
  "$@"
