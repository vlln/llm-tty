#!/usr/bin/env bash
set -euo pipefail

# Single-script SSH launcher:
# - interactive password / host-key confirmation happens inside this ssh process
# - after login, it exports LLM_TTY_TELL_URL remotely and execs the final program
host="${1:-localhost}"
tell_url="${LLM_TTY_TELL_URL:?LLM_TTY_TELL_URL is required}"

remote_script=""
printf -v remote_script '%sexport LLM_TTY_TELL_URL=%q; ' "$remote_script" "$tell_url"
remote_script+="exec /bin/bash -i"

printf -v remote_command '/bin/bash -lc %q' "$remote_script"

exec ssh -tt "$host" "$remote_command"
