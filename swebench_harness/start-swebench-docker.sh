#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -P "$SCRIPT_DIR/.." && pwd)"
repo_path="${1:-}"
image="${2:-python:3.10-slim}"
tell_url="${LLM_TTY_TELL_URL:?LLM_TTY_TELL_URL is required}"
tell_helper="$(<"$PROJECT_ROOT/bin/tell")"
tell_helper_b64="$(printf '%s' "$tell_helper" | base64 -w0)"

if [[ -z "$repo_path" ]]; then
  echo "repo path is required: pass it as the first argument" >&2
  exit 1
fi

repo_path="$(cd "$repo_path" && pwd)"

if [[ "${LLM_TTY_LAUNCHER_MODE:-}" == "describe" ]]; then
  cat <<EOF
{"display_name":"swebench-docker","prompt_text":"The current execution environment is a Docker container shell for a SWE-bench task. The target repository is already mounted at /workspace. Final evaluation only looks at changes in that repository worktree. Once the patch is ready, call escape immediately to return control. If needed, you may install the minimum dependencies required for this task.","interactive_startup":false,"tell_server_host":"0.0.0.0","ready_command":"tell \"Environment is ready. Waiting for the task.\""}
EOF
  exit 0
fi

gateway="$(docker network inspect bridge -f '{{(index .IPAM.Config 0).Gateway}}' 2>/dev/null || true)"
container_tell_url="$tell_url"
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

docker run --rm -it \
  -v "$repo_path:/workspace" \
  -w /workspace \
  -e LLM_TTY_TELL_URL="$container_tell_url" \
  -e LLM_TTY_TELL_HELPER_B64="$tell_helper_b64" \
  "$image" \
  /bin/bash -lc '
set -euo pipefail
helper_dir=${TMPDIR:-/tmp}/llm-tty-swebench-bin.$$
mkdir -p "$helper_dir"
printf "%s" "$LLM_TTY_TELL_HELPER_B64" | base64 -d >"$helper_dir/tell"
cat >"$helper_dir/escape" <<'EOF'
#!/usr/bin/env sh
set -eu
if [ "$#" -eq 0 ]; then
  exec tell "__LLM_TTY_ESCAPE__"
fi
exec tell "$*"
EOF
chmod +x "$helper_dir/tell" "$helper_dir/escape"
export PATH="$helper_dir:$PATH"
set +H
exec bash -i
'
