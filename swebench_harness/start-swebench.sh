#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -P "$SCRIPT_DIR/.." && pwd)"
shell="${SHELL:-/bin/bash}"
repo_path="${1:-}"
tell_url="${LLM_TTY_TELL_URL:?LLM_TTY_TELL_URL is required}"

if [[ -z "$repo_path" ]]; then
  echo "repo path is required: pass it as the first argument" >&2
  exit 1
fi

repo_path="$(cd "$repo_path" && pwd)"
tell_helper="$(<"$PROJECT_ROOT/bin/tell")"

if [[ "${LLM_TTY_LAUNCHER_MODE:-}" == "describe" ]]; then
  cat <<'EOF'
{"display_name":"swebench-shell","prompt_text":"当前执行环境是一个用于 SWE-bench 任务的隔离 shell，工作目录已经切到目标仓库。最终结果只看当前仓库工作树中的改动；当你确认补丁已经准备好时，直接调用 escape 交还控制权。","interactive_startup":false,"tell_server_host":"127.0.0.1","ready_command":"tell \"环境已就绪，等待任务\""}
EOF
  exit 0
fi

helper_dir="${TMPDIR:-/tmp}/llm-tty-swebench-bin.$$"
mkdir -p "$helper_dir"
tell_path="$helper_dir/tell"
escape_path="$helper_dir/escape"
bashrc_path="$helper_dir/bashrc"

printf '%s\n' "$tell_helper" >"$tell_path"

cat >"$escape_path" <<'EOF'
#!/usr/bin/env sh
set -eu

if [ "$#" -eq 0 ]; then
  exec tell "__LLM_TTY_ESCAPE__"
fi

exec tell "$*"
EOF

cat >"$bashrc_path" <<'EOF'
set +H
EOF

chmod +x "$tell_path" "$escape_path"

export LLM_TTY_TELL_URL="$tell_url"
export LLM_TTY_SWEBENCH_REPO="$repo_path"
export PATH="$helper_dir:$PATH"

cd "$repo_path"
if [[ "$(basename "$shell")" == "bash" ]]; then
  exec "$shell" --rcfile "$bashrc_path" -i
fi

exec "$shell" -i
