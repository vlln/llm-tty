#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
shell="${SHELL:-/bin/bash}"
tell_url="${LLM_TTY_TELL_URL:?LLM_TTY_TELL_URL is required}"

if [[ "${LLM_TTY_LAUNCHER_MODE:-}" == "describe" ]]; then
  cat <<'EOF'
{"display_name":"local","prompt_text":"当前执行环境是一个交互 shell，由 launcher 建立。llm-tty 核心只提供稳定的带外信道坐标；在这个 shell 环境中，如需交还控制权、确认目标或等待用户回复，请直接使用 tell 命令。","interactive_startup":false,"tell_server_host":"127.0.0.1","ready_command":"tell \"环境已就绪，等待指令\""}
EOF
  exit 0
fi

export LLM_TTY_TELL_URL="$tell_url"
export PATH="$SCRIPT_DIR:$PATH"

exec "$shell" -i
