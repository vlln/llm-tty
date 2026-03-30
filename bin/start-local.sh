#!/usr/bin/env bash
set -euo pipefail

shell="${SHELL:-/bin/bash}"
tell_url="${LLM_TTY_TELL_URL:?LLM_TTY_TELL_URL is required}"

export LLM_TTY_TELL_URL="$tell_url"

exec "$shell" -i
