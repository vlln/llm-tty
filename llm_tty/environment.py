from __future__ import annotations

import os
import shlex
from dataclasses import dataclass
from pathlib import Path


@dataclass
class EnvironmentSpec:
    command: list[str]
    env: dict[str, str]
    cwd: str | None
    display_name: str
    prompt_text: str
    escape_name: str
    escape_marker: str
    tell_server_host: str = "127.0.0.1"
    ready_command: str | None = None


def resolve_environment(
    *,
    launcher_text: str | None,
    program_text: str | None,
    bootstrap_text: str | None,
    cwd: str | None,
    tell_port: int,
    project_root: Path,
) -> EnvironmentSpec:
    default_shell = os.environ.get("SHELL", "/bin/bash")
    normalized_launcher = (launcher_text or "").strip()
    normalized_program = (program_text or "").strip()
    normalized_bootstrap = (bootstrap_text or "").strip()
    tell_url = f"127.0.0.1:{tell_port}"
    launcher_path = normalized_launcher or shlex.quote(str(project_root / "bin" / "start-local.sh"))
    display_name = "launcher" if normalized_launcher else "local"
    tell_server_host = "0.0.0.0" if normalized_launcher else "127.0.0.1"

    launcher_env = {
        "LLM_TTY_TELL_HOST": "127.0.0.1",
        "LLM_TTY_TELL_PORT": str(tell_port),
        "LLM_TTY_TELL_URL": tell_url,
        "LLM_TTY_PROGRAM": normalized_program or "",
        "LLM_TTY_BOOTSTRAP": normalized_bootstrap or "",
        "LLM_TTY_CWD": cwd or "",
    }
    return EnvironmentSpec(
        command=[default_shell, "-lc", launcher_path],
        env=launcher_env,
        cwd=None,
        display_name=display_name,
        prompt_text=(
            "当前执行环境由启动脚本建立。"
            "该环境唯一的出口方式是 tell。"
            "如需交还控制权，必须使用当前环境中已准备好的 LLM_TTY_TELL_URL。"
            "输出 tell 后，本轮自主执行立即结束，等待用户决定是继续还是退出。"
        ),
        escape_name="tell",
        escape_marker="tell=",
        tell_server_host=tell_server_host,
        ready_command=None,
    )
