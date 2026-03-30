#!/usr/bin/env bash
set -euo pipefail

shell="${SHELL:-/bin/bash}"
tell_url="${LLM_TTY_TELL_URL:?LLM_TTY_TELL_URL is required}"
program="${LLM_TTY_PROGRAM:-}"
bootstrap="${LLM_TTY_BOOTSTRAP:-}"
cwd="${LLM_TTY_CWD:-}"

if [[ -n "$cwd" ]]; then
  cd "$cwd"
fi

export LLM_TTY_TELL_URL="$tell_url"

if [[ -n "$bootstrap" ]]; then
  eval "$bootstrap"
fi

if [[ -n "$program" ]]; then
  exec /bin/sh -lc "$program"
fi

exec "$shell" -i
