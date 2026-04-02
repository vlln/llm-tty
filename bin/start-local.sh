#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
shell="${SHELL:-/bin/bash}"
tell_url="${LLM_TTY_TELL_URL:?LLM_TTY_TELL_URL is required}"

if [[ "${LLM_TTY_LAUNCHER_MODE:-}" == "describe" ]]; then
  cat <<'EOF'
{"display_name":"local","interactive_startup":false,"tell_server_host":"127.0.0.1","ready_command":"tell \"Environment is ready. Waiting for instructions.\"","submit_mode":"shell_block","interactive_foreground":false}
EOF
  exit 0
fi

export LLM_TTY_TELL_URL="$tell_url"
export LLM_TTY_INTERACTIVE_FOREGROUND=0
export GIT_PAGER=cat
export PAGER=cat
export MANPAGER=cat
export LESS=FRX
export PS1='[\t] \u@\h:\w\$ '
export PATH="$SCRIPT_DIR:$PATH"

exec "$shell" -i
