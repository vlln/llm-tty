#!/usr/bin/env bash
set -euo pipefail

container="${1:-${LLM_TTY_DOCKER_CONTAINER:-}}"
if [[ -z "$container" ]]; then
  echo "container name is required: pass it as the first argument or set LLM_TTY_DOCKER_CONTAINER" >&2
  exit 1
fi

tell_url="${LLM_TTY_TELL_URL:?LLM_TTY_TELL_URL is required}"
image="python:3.10-slim"

if ! docker inspect "$container" >/dev/null 2>&1; then
  docker run -d --rm --name "$container" "$image" sleep infinity >/dev/null
elif [[ "$(docker inspect -f '{{.State.Running}}' "$container")" != "true" ]]; then
  docker start "$container" >/dev/null
fi

container_script=""
printf -v container_script '%sexport LLM_TTY_TELL_URL=%q; ' "$container_script" "$tell_url"
container_script+="if command -v bash >/dev/null 2>&1; then exec bash -i; else exec sh -i; fi"

exec docker exec -it "$container" /bin/sh -lc "$container_script"
