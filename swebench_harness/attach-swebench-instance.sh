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

container_tell_url="$tell_url"
gateway="$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.Gateway}}{{end}}' "$container_name" 2>/dev/null || true)"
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
print(urlunparse(parsed._replace(netloc=f"{userinfo}{gateway}{port}")))
PY
)"
fi

docker start "$container_name" >/dev/null

container_script=""
printf -v container_script '%sexport LLM_TTY_TELL_URL=%q\n' "$container_script" "$container_tell_url"
container_script+=$'helper_dir="${TMPDIR:-/tmp}/llm-tty-bin.$$"\n'
container_script+=$'mkdir -p "$helper_dir"\n'
container_script+=$'tell_path="$helper_dir/tell"\n'
container_script+='cat >"$tell_path" <<'\''__LLM_TTY_TELL__'\'''
container_script+=$'\n'
container_script+=$'#!/usr/bin/env sh\n'
container_script+=$'set -eu\n'
container_script+=$'\n'
container_script+=$'tell_url="${LLM_TTY_TELL_URL:?LLM_TTY_TELL_URL is required}"\n'
container_script+=$'if command -v python3 >/dev/null 2>&1; then\n'
container_script+=$'  exec python3 -c '\''import sys, urllib.parse, urllib.request; url=sys.argv[1]; message=" ".join(sys.argv[2:]); body=urllib.parse.urlencode({"tell": message}).encode("utf-8"); response=urllib.request.urlopen(urllib.request.Request(url, data=body, method="POST")); sys.stdout.buffer.write(response.read())'\'' "$tell_url" "$@"\n'
container_script+=$'fi\n'
container_script+=$'\n'
container_script+=$'if command -v curl >/dev/null 2>&1; then\n'
container_script+=$'  exec curl --fail --silent --show-error -X POST "$tell_url" --data-urlencode "tell=$*"\n'
container_script+=$'fi\n'
container_script+=$'\n'
container_script+=$'echo "tell helper requires curl or python3" >&2\n'
container_script+=$'exit 127\n'
container_script+=$'__LLM_TTY_TELL__\n'
container_script+=$'chmod +x "$tell_path"\n'
container_script+=$'escape_path="$helper_dir/escape"\n'
container_script+='cat >"$escape_path" <<'\''__LLM_TTY_ESCAPE__'\'''
container_script+=$'\n'
container_script+=$'#!/usr/bin/env sh\n'
container_script+=$'set -eu\n'
container_script+=$'if [ "$#" -eq 0 ]; then\n'
container_script+=$'  echo "usage: escape <summary>" >&2\n'
container_script+=$'  exit 2\n'
container_script+=$'fi\n'
container_script+=$'exec tell "__LLM_TTY_ESCAPE__"\n'
container_script+=$'__LLM_TTY_ESCAPE__\n'
container_script+=$'chmod +x "$escape_path"\n'
container_script+=$'export PATH="$helper_dir:$PATH"\n'
container_script+=$'source /opt/miniconda3/bin/activate testbed >/dev/null 2>&1 || conda activate testbed >/dev/null 2>&1 || true\n'
container_script+=$'export PS1="[\\t] \\u@\\h:\\w\\$ "\n'
container_script+=$'exec bash -i\n'

exec docker exec -it -w /testbed "$container_name" /bin/bash -lc "$container_script"
