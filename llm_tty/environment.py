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


def format_ssh_command_template(
    template: str,
    *,
    host: str,
    remote_command: str,
    local_tell_port: int,
    remote_tell_port: int,
    control_path: str | None,
) -> list[str]:
    return shlex.split(
        template.format(
            host=host,
            remote_command=remote_command,
            local_tell_port=local_tell_port,
            remote_tell_port=remote_tell_port,
            control_path=control_path or "",
        )
    )


def resolve_environment(
    *,
    env_name: str,
    program_text: str | None,
    bootstrap_text: str | None,
    docker_container: str | None,
    docker_tell_host: str | None,
    ssh_host: str | None,
    ssh_launcher: str | None,
    ssh_control_path: str | None,
    cwd: str | None,
    tell_port: int,
    ssh_tell_port: int | None = None,
) -> EnvironmentSpec:
    normalized_program = (program_text or "").strip()
    normalized_bootstrap = (bootstrap_text or "").strip()
    default_shell = os.environ.get("SHELL", "/bin/bash")

    if env_name == "local":
        tell_url = f"127.0.0.1:{tell_port}"
        env = {"LLM_TTY_TELL_URL": tell_url}
        prompt_text = (
            "当前执行环境是本地 shell。"
            "该环境唯一的出口方式是 tell。"
            "如需交还控制权，必须使用环境变量 LLM_TTY_TELL_URL，例如："
            'curl -X POST ${LLM_TTY_TELL_URL} -d "tell=问题/结论"。'
            "输出 tell 后，本轮自主执行立即结束，等待用户决定是继续还是退出。"
        )
        if not normalized_bootstrap and not normalized_program:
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
        script = _build_bootstrap_script(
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

    if env_name == "docker":
        if not docker_container:
            raise ValueError("--docker-container is required when --env docker")
        container_tell_host = (docker_tell_host or "host.docker.internal").strip()
        if not container_tell_host:
            raise ValueError("--docker-tell-host must not be empty when --env docker")
        tell_url = f"{container_tell_host}:{tell_port}"
        script = _build_bootstrap_script(
            program_text=normalized_program or "/bin/bash -i",
            bootstrap_text=normalized_bootstrap,
            cwd=cwd,
            exports={"LLM_TTY_TELL_URL": tell_url},
        )
        return EnvironmentSpec(
            command=["docker", "exec", "-it", docker_container, "/bin/bash", "-lc", script],
            env={},
            cwd=None,
            display_name=f"docker:{docker_container}",
            prompt_text=(
                "当前执行环境在 docker 容器 shell 中。"
                "该环境唯一的出口方式是 tell。"
                "如需交还控制权，必须使用环境变量 LLM_TTY_TELL_URL，例如："
                'curl -X POST ${LLM_TTY_TELL_URL} -d "tell=问题/结论"。'
                "输出 tell 后，本轮自主执行立即结束，等待用户决定是继续还是退出。"
            ),
            escape_name="tell",
            escape_marker="tell=",
            tell_server_host="0.0.0.0",
            ready_command=None,
        )

    if env_name == "ssh":
        if not ssh_host:
            raise ValueError("--ssh-host is required when --env ssh")
        remote_tell_port = ssh_tell_port or tell_port
        tell_url = f"127.0.0.1:{remote_tell_port}"
        script = _build_bootstrap_script(
            program_text=normalized_program or "/bin/bash -i",
            bootstrap_text=normalized_bootstrap,
            cwd=cwd,
            exports={"LLM_TTY_TELL_URL": tell_url},
        )
        remote_command = f"/bin/bash -lc {shlex.quote(script)}"
        launcher_template = (ssh_launcher or "").strip()
        if launcher_template:
            command = format_ssh_command_template(
                launcher_template,
                host=ssh_host,
                remote_command=remote_command,
                local_tell_port=tell_port,
                remote_tell_port=remote_tell_port,
                control_path=ssh_control_path,
            )
        else:
            command = [
                "ssh",
                "-tt",
            ]
            if ssh_control_path:
                command.extend(["-o", f"ControlPath={ssh_control_path}"])
            command.extend([
                "-R",
                f"{remote_tell_port}:127.0.0.1:{tell_port}",
                ssh_host,
                remote_command,
            ])
        return EnvironmentSpec(
            command=command,
            env={},
            cwd=None,
            display_name=f"ssh:{ssh_host}",
            prompt_text=(
                "当前执行环境在远端 SSH shell 中。"
                "该环境唯一的出口方式是 tell。"
                "如需交还控制权，必须使用环境变量 LLM_TTY_TELL_URL，例如："
                'curl -X POST ${LLM_TTY_TELL_URL} -d "tell=问题/结论"。'
                "输出 tell 后，本轮自主执行立即结束，等待用户决定是继续还是退出。"
            ),
            escape_name="tell",
            escape_marker="tell=",
            tell_server_host="127.0.0.1",
            ready_command=None,
        )

    raise ValueError(f"unsupported environment: {env_name}")


def _build_bootstrap_script(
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
