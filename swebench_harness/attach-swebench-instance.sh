#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
container_name="${1:-}"
if [[ -z "$container_name" ]]; then
  echo "container name is required: pass it as the first argument" >&2
  exit 1
fi

tell_url="${LLM_TTY_TELL_URL:?LLM_TTY_TELL_URL is required}"

if [[ "${LLM_TTY_LAUNCHER_MODE:-}" == "describe" ]]; then
  cat <<'EOF'
{"display_name":"swebench-instance","interactive_startup":false,"tell_server_host":"0.0.0.0","ready_command":"printf 'Environment is ready. Waiting for the task.\\n'","submit_mode":"shell_block","interactive_foreground":false}
EOF
  exit 0
fi

docker start "$container_name" >/dev/null

container_tell_url="$tell_url"
gateway="$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.Gateway}}{{end}}' "$container_name" 2>/dev/null || true)"
if [[ -n "$gateway" ]]; then
  container_tell_url="$(python3 - "$tell_url" "$gateway" <<'PY'
import ipaddress
import sys
from urllib.parse import urlparse, urlunparse

url, gateway = sys.argv[1], sys.argv[2]
parsed = urlparse(url)
if parsed.hostname not in {"127.0.0.1", "localhost", "0.0.0.0"}:
    print(url)
    raise SystemExit
try:
    ipaddress.ip_address(gateway)
except ValueError:
    print(url)
    raise SystemExit

userinfo = ""
if parsed.username is not None:
    userinfo = parsed.username
    if parsed.password is not None:
        userinfo += f":{parsed.password}"
    userinfo += "@"
port = f":{parsed.port}" if parsed.port is not None else ""
print(urlunparse(parsed._replace(netloc=f"{userinfo}{gateway}{port}")))
PY
)"
fi

helper_src="$SCRIPT_DIR/attach-swebench-helper.sh"
helper_dir="/tmp/llm-tty-bin"
tell_path="$helper_dir/tell"
escape_path="$helper_dir/escape"

docker exec "$container_name" /bin/bash -lc "$(printf 'mkdir -p %q' "$helper_dir")" >/dev/null
docker cp "$helper_src" "${container_name}:${tell_path}"
docker exec "$container_name" /bin/bash -lc "$(printf 'chmod +x %q && ln -sf %q %q' "$tell_path" "$tell_path" "$escape_path")" >/dev/null

launcher_env_json="$(
  python3 - "$container_tell_url" "$helper_dir" <<'PY'
import json
import sys

tell_url, helper_dir = sys.argv[1], sys.argv[2]
print(json.dumps({
    "LLM_TTY_TELL_URL": tell_url,
    "PATH_prefix": helper_dir,
    "GIT_PAGER": "cat",
    "PAGER": "cat",
    "LESS": "",
    "workdir": "/testbed",
}))
PY
)"

container_script="$(cat <<EOF
export LLM_TTY_TELL_URL=$(printf '%q' "$container_tell_url")
export PATH=$(printf '%q' "$helper_dir"):\$PATH
export GIT_PAGER=cat
export PAGER=cat
export LESS=
source /opt/miniconda3/bin/activate testbed >/dev/null 2>&1 || conda activate testbed >/dev/null 2>&1 || true
printf '%s\n' $(printf '%q' "__LLM_TTY_LAUNCHER_ENV__ $launcher_env_json")
export PS1="[\\t] \\u@\\h:\\w\\$ "
exec bash -i
EOF
)"

exec docker exec -it -w /testbed "$container_name" /bin/bash -lc "$container_script"
