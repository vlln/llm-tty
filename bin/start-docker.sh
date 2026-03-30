#!/usr/bin/env bash
set -euo pipefail

container="${LLM_TTY_DOCKER_CONTAINER:?LLM_TTY_DOCKER_CONTAINER is required}"
local_tell_port="${LLM_TTY_TELL_PORT:?LLM_TTY_TELL_PORT is required}"
default_shell="${LLM_TTY_DEFAULT_SHELL:-/bin/bash}"
program="${LLM_TTY_PROGRAM:-$default_shell -i}"
bootstrap="${LLM_TTY_BOOTSTRAP:-}"
cwd="${LLM_TTY_CWD:-}"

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
container_script+="exec ${program}"

exec docker exec -it "$container" /bin/bash -lc "$container_script"
