#!/usr/bin/env bash
set -euo pipefail

shell="${SHELL:-/bin/bash}"
tell_host="${LLM_TTY_TELL_HOST:?LLM_TTY_TELL_HOST is required}"
tell_port="${LLM_TTY_TELL_PORT:?LLM_TTY_TELL_PORT is required}"

export LLM_TTY_TELL_URL="http://${tell_host}:${tell_port}"

exec "$shell" -i
