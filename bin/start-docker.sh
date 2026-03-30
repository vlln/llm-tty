#!/usr/bin/env bash
set -euo pipefail

container="${1:-${LLM_TTY_DOCKER_CONTAINER:-}}"
if [[ -z "$container" ]]; then
  echo "container name is required: pass it as the first argument or set LLM_TTY_DOCKER_CONTAINER" >&2
  exit 1
fi

local_tell_port="${LLM_TTY_TELL_PORT:?LLM_TTY_TELL_PORT is required}"
default_shell="${LLM_TTY_DEFAULT_SHELL:-/bin/bash}"
bootstrap="${LLM_TTY_BOOTSTRAP:-}"
cwd="${LLM_TTY_CWD:-}"
image="${LLM_TTY_DOCKER_IMAGE:-python:3.10-slim}"

if ! docker inspect "$container" >/dev/null 2>&1; then
  docker run -d --rm --name "$container" "$image" sleep infinity >/dev/null
elif [[ "$(docker inspect -f '{{.State.Running}}' "$container")" != "true" ]]; then
  docker start "$container" >/dev/null
fi

docker_tell_host="${LLM_TTY_DOCKER_TELL_HOST:-}"
if [[ -z "$docker_tell_host" ]]; then
  docker_tell_host="$(
    docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}'
  )"
fi

container_script=""
if [[ -n "$cwd" ]]; then
  printf -v container_script '%scd %q; ' "$container_script" "$cwd"
fi
printf -v container_script '%sexport LLM_TTY_TELL_URL=%q; ' "$container_script" "${docker_tell_host}:${local_tell_port}"
if [[ -n "$bootstrap" ]]; then
  container_script+="${bootstrap}; "
fi

if [[ -n "${LLM_TTY_PROGRAM:-}" ]]; then
  program="${LLM_TTY_PROGRAM}"
else
  program='if command -v bash >/dev/null 2>&1; then exec bash -i; else exec sh -i; fi'
fi
container_script+="exec /bin/sh -lc $(printf '%q' "$program")"

exec docker exec -it "$container" /bin/sh -lc "$container_script"
