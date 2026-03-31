#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
shell="${SHELL:-/bin/bash}"
tell_url="${LLM_TTY_TELL_URL:?LLM_TTY_TELL_URL is required}"

if [[ "${LLM_TTY_LAUNCHER_MODE:-}" == "describe" ]]; then
  cat <<'EOF'
{"display_name":"local","prompt_text":"The current execution environment is an interactive shell created by the launcher. The llm-tty core only provides stable out-of-band channel coordinates. In this shell, use the `tell` command whenever you need to return control, confirm the goal, or wait for user input.","interactive_startup":false,"tell_server_host":"127.0.0.1","ready_command":"tell \"Environment is ready. Waiting for instructions.\""}
EOF
  exit 0
fi

export LLM_TTY_TELL_URL="$tell_url"
export PATH="$SCRIPT_DIR:$PATH"

exec "$shell" -i
