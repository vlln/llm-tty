from __future__ import annotations

import os
import shlex
from dataclasses import dataclass
from pathlib import Path


@dataclass
class EnvironmentSpec:
    command: list[str]
    env: dict[str, str]
    display_name: str
    prompt_text: str
    tell_server_host: str = "127.0.0.1"
    ready_command: str | None = None


def resolve_environment(
    *,
    launcher_text: str | None,
    tell_port: int,
    project_root: Path,
) -> EnvironmentSpec:
    default_shell = os.environ.get("SHELL", "/bin/bash")
    normalized_launcher = (launcher_text or "").strip()
    tell_url = f"http://127.0.0.1:{tell_port}"
    launcher_path = normalized_launcher or shlex.quote(str(project_root / "bin" / "start-local.sh"))
    display_name = "launcher" if normalized_launcher else "local"
    tell_server_host = "0.0.0.0" if normalized_launcher else "127.0.0.1"

    launcher_env = {
        "LLM_TTY_TELL_HOST": "127.0.0.1",
        "LLM_TTY_TELL_PORT": str(tell_port),
        "LLM_TTY_TELL_URL": tell_url,
    }
    
    return EnvironmentSpec(
        command=[default_shell, "-lc", launcher_path],
        env=launcher_env,
        display_name=display_name,
        prompt_text=(
            "当前执行环境由启动脚本建立。该环境提供了带外信道供你交还控制权或确认目标。\n"
            "如果你需要停顿并等待人类回复，请使用该环境提供的原生手段（如 shell 中的 curl 命令），"
            "向 LLM_TTY_TELL_URL 发起包含 tell=... 参数的 POST 请求。\n"
            "请求发起后，环境会原生阻塞挂起，系统会将请求转发给人类，并将人类的回复作为响应体原样返回给你。"
        ),
        tell_server_host=tell_server_host,
        ready_command=None,
    )
