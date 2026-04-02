#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
PRESET_FILE="${SCRIPT_DIR}/presets/light-10.txt"

DEFAULT_REPEATS="${LLM_TTY_EXPERIMENT_REPEATS:-3}"

exec python3 "${SCRIPT_DIR}/run_experiment.py" \
  --instances-file "${PRESET_FILE}" \
  --repeats "${DEFAULT_REPEATS}" \
  "$@"
