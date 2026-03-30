#!/usr/bin/env bash
set -euo pipefail

# Single-script SSH launcher:
# - interactive password / host-key confirmation happens inside this ssh process
# - after login, it exports LLM_TTY_TELL_URL remotely and execs the final program
host="${LLM_TTY_SSH_HOST:-localhost}"
local_tell_port="${LLM_TTY_TELL_PORT:?LLM_TTY_TELL_PORT is required}"
default_shell="${LLM_TTY_DEFAULT_SHELL:-/bin/bash}"
program="${LLM_TTY_PROGRAM:-$default_shell -i}"
bootstrap="${LLM_TTY_BOOTSTRAP:-}"
cwd="${LLM_TTY_CWD:-}"

remote_tell_port="${LLM_TTY_REMOTE_TELL_PORT:-}"
if [[ -z "$remote_tell_port" ]]; then
  remote_tell_port="$(
    python3 - <<'PY'
import socket

sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
sock.bind(("127.0.0.1", 0))
print(sock.getsockname()[1])
sock.close()
PY
  )"
fi

remote_script=""
if [[ -n "$cwd" ]]; then
  printf -v remote_script '%scd %q; ' "$remote_script" "$cwd"
fi
printf -v remote_script '%sexport LLM_TTY_TELL_URL=%q; ' "$remote_script" "127.0.0.1:${remote_tell_port}"
if [[ -n "$bootstrap" ]]; then
  remote_script+="${bootstrap}; "
fi
remote_script+="exec ${program}"

printf -v remote_command '/bin/bash -lc %q' "$remote_script"

exec ssh -tt -R "${remote_tell_port}:127.0.0.1:${local_tell_port}" "$host" "$remote_command"
