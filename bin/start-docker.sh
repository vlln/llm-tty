#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
container="${1:-${LLM_TTY_DOCKER_CONTAINER:-}}"
if [[ -z "$container" ]]; then
  echo "container name is required: pass it as the first argument or set LLM_TTY_DOCKER_CONTAINER" >&2
  exit 1
fi

tell_url="${LLM_TTY_TELL_URL:?LLM_TTY_TELL_URL is required}"
image="python:3.10-slim"
tell_helper="$(<"$SCRIPT_DIR/tell")"

if [[ "${LLM_TTY_LAUNCHER_MODE:-}" == "describe" ]]; then
  cat <<'EOF'
{"display_name":"docker","prompt_text":"The current execution environment was created by the Docker launcher. The llm-tty core only provides stable out-of-band channel coordinates. The launcher has already injected the `tell` command into the container shell. Use it whenever you need to return control, confirm the goal, or wait for user input.","interactive_startup":true,"tell_server_host":"0.0.0.0","ready_command":"tell \"Environment is ready. Waiting for instructions.\""}
EOF
  exit 0
fi

if ! docker inspect "$container" >/dev/null 2>&1; then
  docker run -d --rm --name "$container" "$image" sleep infinity >/dev/null
elif [[ "$(docker inspect -f '{{.State.Running}}' "$container")" != "true" ]]; then
  docker start "$container" >/dev/null
fi

container_tell_url="$tell_url"
gateway="$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.Gateway}}{{end}}' "$container")"
if [[ -n "$gateway" ]]; then
  container_tell_url="$(python3 - "$tell_url" "$gateway" <<'PY'
import sys
from urllib.parse import urlparse, urlunparse

url, gateway = sys.argv[1], sys.argv[2]
parsed = urlparse(url)
if parsed.hostname not in {"127.0.0.1", "localhost", "0.0.0.0"}:
    print(url)
    raise SystemExit

userinfo = ""
if parsed.username is not None:
    userinfo = parsed.username
    if parsed.password is not None:
        userinfo += f":{parsed.password}"
    userinfo += "@"
port = f":{parsed.port}" if parsed.port is not None else ""
netloc = f"{userinfo}{gateway}{port}"
print(urlunparse(parsed._replace(netloc=netloc)))
PY
)"
fi

container_script=""
printf -v container_script '%sexport LLM_TTY_TELL_URL=%q\n' "$container_script" "$container_tell_url"
container_script+=$'helper_dir="${TMPDIR:-/tmp}/llm-tty-bin.$$"\n'
container_script+=$'mkdir -p "$helper_dir"\n'
container_script+=$'helper_path="$helper_dir/tell"\n'
container_script+='cat >"$helper_path" <<'\''__LLM_TTY_TELL__'\'''
container_script+=$'\n'
container_script+="$tell_helper"$'\n'
container_script+=$'__LLM_TTY_TELL__\n'
container_script+=$'chmod +x "$helper_path"\n'
container_script+=$'export PATH="$helper_dir:$PATH"\n'
container_script+=$'if command -v bash >/dev/null 2>&1; then exec bash -i; else exec sh -i; fi'

exec docker exec -it "$container" /bin/sh -lc "$container_script"
