from __future__ import annotations

import os
import shlex
from dataclasses import dataclass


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
) -> EnvironmentSpec:
    default_shell = os.environ.get("SHELL", "/bin/bash")
    normalized_launcher = (launcher_text or "").strip()
    normalized_program = (program_text or "").strip()
    normalized_bootstrap = (bootstrap_text or "").strip()
    tell_url = f"127.0.0.1:{tell_port}"

    if not normalized_launcher:
        prompt_text = (
            "当前执行环境是本地 shell。"
            "该环境唯一的出口方式是 tell。"
            "如需交还控制权，必须使用环境变量 LLM_TTY_TELL_URL，例如："
            'curl -X POST ${LLM_TTY_TELL_URL} -d "tell=问题/结论"。'
            "输出 tell 后，本轮自主执行立即结束，等待用户决定是继续还是退出。"
        )
        env = {"LLM_TTY_TELL_URL": tell_url}
        if not normalized_program and not normalized_bootstrap:
            return EnvironmentSpec(
                command=[default_shell, "-i"],
                env=env,
                cwd=cwd,
                display_name="local",
                prompt_text=prompt_text,
                escape_name="tell",
                escape_marker="tell=",
                tell_server_host="127.0.0.1",
                ready_command=f'curl -X POST {tell_url} -d "tell=已就绪，请下达任务。"',
            )
        script = build_program_script(
            program_text=normalized_program or f"{shlex.quote(default_shell)} -i",
            bootstrap_text=normalized_bootstrap,
            cwd=cwd,
            exports=env,
        )
        return EnvironmentSpec(
            command=[default_shell, "-lc", script],
            env={},
            cwd=None,
            display_name="local",
            prompt_text=prompt_text,
            escape_name="tell",
            escape_marker="tell=",
            tell_server_host="127.0.0.1",
            ready_command=f'curl -X POST {tell_url} -d "tell=已就绪，请下达任务。"',
        )

    launcher_env = {
        "LLM_TTY_TELL_HOST": "127.0.0.1",
        "LLM_TTY_TELL_PORT": str(tell_port),
        "LLM_TTY_TELL_URL": tell_url,
        "LLM_TTY_PROGRAM": normalized_program or "",
        "LLM_TTY_BOOTSTRAP": normalized_bootstrap or "",
        "LLM_TTY_CWD": cwd or "",
        "LLM_TTY_DEFAULT_SHELL": default_shell,
    }
    return EnvironmentSpec(
        command=[default_shell, "-lc", normalized_launcher],
        env=launcher_env,
        cwd=None,
        display_name="launcher",
        prompt_text=(
            "当前执行环境由用户提供的启动脚本建立。"
            "该环境唯一的出口方式是 tell。"
            "如需交还控制权，必须使用当前环境中已准备好的 LLM_TTY_TELL_URL。"
            "输出 tell 后，本轮自主执行立即结束，等待用户决定是继续还是退出。"
        ),
        escape_name="tell",
        escape_marker="tell=",
        tell_server_host="0.0.0.0",
        ready_command=None,
    )


def build_program_script(
    *,
    program_text: str,
    bootstrap_text: str,
    cwd: str | None,
    exports: dict[str, str],
) -> str:
    parts: list[str] = []
    if cwd:
        parts.append(f"cd {shlex.quote(cwd)}")
    for key, value in exports.items():
        parts.append(f"export {key}={shlex.quote(value)}")
    if bootstrap_text:
        parts.append(bootstrap_text)
    parts.append(f"exec {program_text}")
    return "; ".join(parts)
