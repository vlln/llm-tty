from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass
class EnvironmentSpec:
    command: list[str]
    env: dict[str, str]
    display_name: str
    prompt_text: str
    interactive_startup: bool = False
    tell_server_host: str = "127.0.0.1"
    ready_command: str | None = None


def resolve_environment(
    *,
    launcher_text: str,
    display_name: str,
    interactive_startup: bool,
    tell_port: int,
) -> EnvironmentSpec:
    default_shell = os.environ.get("SHELL", "/bin/bash")
    launcher_path = launcher_text.strip()
    tell_server_host = "0.0.0.0" if interactive_startup else "127.0.0.1"

    launcher_env = {
        "LLM_TTY_TELL_HOST": "127.0.0.1",
        "LLM_TTY_TELL_PORT": str(tell_port),
    }

    return EnvironmentSpec(
        command=[default_shell, "-lc", launcher_path],
        env=launcher_env,
        display_name=display_name,
        prompt_text=(
            "当前执行环境由启动脚本建立。llm-tty 核心只提供一条稳定的带外信道坐标："
            "LLM_TTY_TELL_HOST 与 LLM_TTY_TELL_PORT。\n"
            "如果你需要交还控制权、确认目标或等待人类回复，请使用当前环境原生提供的方式触发这条信道。"
            "具体命令、协议、阻塞语义与返回内容都由该环境自行定义，而不是由 llm-tty 核心规定。"
        ),
        interactive_startup=interactive_startup,
        tell_server_host=tell_server_host,
        ready_command=None,
    )
