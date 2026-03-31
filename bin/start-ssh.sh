#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Single-script SSH launcher:
# - interactive password / host-key confirmation happens inside this ssh process
# - after login, it exports LLM_TTY_TELL_URL, installs a tell helper remotely, and execs the final program
host="${1:-localhost}"
tell_url="${LLM_TTY_TELL_URL:?LLM_TTY_TELL_URL is required}"
tell_helper="$(<"$SCRIPT_DIR/tell")"
ssh_reverse_args=()

if readarray -t tell_transport < <(python3 - "$tell_url" <<'PY'
import sys
from urllib.parse import urlparse, urlunparse

url = sys.argv[1]
parsed = urlparse(url)
host = parsed.hostname
port = parsed.port
if host not in {"127.0.0.1", "localhost", "0.0.0.0"} or port is None:
    print(url)
    raise SystemExit

userinfo = ""
if parsed.username is not None:
    userinfo = parsed.username
    if parsed.password is not None:
        userinfo += f":{parsed.password}"
    userinfo += "@"

remote_netloc = f"{userinfo}127.0.0.1:{port}"
print(urlunparse(parsed._replace(netloc=remote_netloc)))
print(f"127.0.0.1:{port}:127.0.0.1:{port}")
PY
); then
  if [[ "${#tell_transport[@]}" -gt 0 ]]; then
    tell_url="${tell_transport[0]}"
  fi
  if [[ "${#tell_transport[@]}" -gt 1 ]]; then
    ssh_reverse_args=(-o ExitOnForwardFailure=yes -R "${tell_transport[1]}")
  fi
fi

if [[ "${LLM_TTY_LAUNCHER_MODE:-}" == "describe" ]]; then
  cat <<'EOF'
{"display_name":"ssh","prompt_text":"The current execution environment was created by the SSH launcher. The llm-tty core only provides stable out-of-band channel coordinates. The launcher has already injected the `tell` command into the remote shell. Use it whenever you need to return control, confirm the goal, or wait for user input.","interactive_startup":true,"tell_server_host":"0.0.0.0","ready_command":"tell \"Environment is ready. Waiting for instructions.\""}
EOF
  exit 0
fi

remote_script=""
printf -v remote_script '%sexport LLM_TTY_TELL_URL=%q\n' "$remote_script" "$tell_url"
remote_script+=$'helper_dir="${TMPDIR:-/tmp}/llm-tty-bin.$$"\n'
remote_script+=$'mkdir -p "$helper_dir"\n'
remote_script+=$'helper_path="$helper_dir/tell"\n'
remote_script+='cat >"$helper_path" <<'\''__LLM_TTY_TELL__'\'''
remote_script+=$'\n'
remote_script+="$tell_helper"$'\n'
remote_script+=$'__LLM_TTY_TELL__\n'
remote_script+=$'chmod +x "$helper_path"\n'
remote_script+=$'export PATH="$helper_dir:$PATH"\n'
remote_script+=$'exec /bin/bash -i'

printf -v remote_command '/bin/bash -lc %q' "$remote_script"

exec ssh -tt "${ssh_reverse_args[@]}" "$host" "$remote_command"
