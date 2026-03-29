from __future__ import annotations

import os
from pathlib import Path
import re
import shlex

from .pty_bridge import Frame


SHELL_PROMPT_RE = re.compile(r"^[^\n]*[A-Za-z0-9_.@:/~-][#$%>] ?$")


@dataclass
class SessionTarget:
    command: list[str]
    env: dict[str, str]
    shell: "ShellLayer | None"


class ShellLayer:
    def __init__(self, prompt_re: re.Pattern[str]) -> None:
        self.prompt_re = prompt_re

    def detect_prompt(self, text: str) -> str:
        for line in reversed(text.splitlines()):
            if line.strip() and self.prompt_re.match(line.rstrip()):
                return line
        return ""


def resolve_target(command_text: str | None) -> SessionTarget:
    if command_text:
        command = shlex.split(command_text, posix=(os.name != "nt"))
    else:
        command = default_command()
    shell = build_shell_layer(command)
    return SessionTarget(command=command, env={}, shell=shell)


def default_command() -> list[str]:
    if os.name == "nt":
        return ["pwsh", "-NoLogo"]
    shell = os.environ.get("SHELL", "/bin/bash")
    return [shell, "-i"]


def build_shell_layer(command: list[str]) -> ShellLayer | None:
    if os.name == "nt":
        return None
    executable = Path(command[0]).name
    if executable not in {"bash", "zsh", "sh"}:
        return None
    return ShellLayer(prompt_re=SHELL_PROMPT_RE)


def apply_shell_layer(target: SessionTarget) -> SessionTarget:
    return target


def consume_shell_frame(shell: ShellLayer, frame: Frame) -> tuple[str, str]:
    text = frame.text
    return text, shell.detect_prompt(text)


def detect_initial_prompt(shell: ShellLayer | None, text: str) -> str:
    return shell.detect_prompt(text) if shell is not None else ""
