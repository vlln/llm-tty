from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import shlex

from .pty_bridge import Frame, PTYBridge


SHELL_PROMPT_RE = re.compile(r"^[^\n]*[A-Za-z0-9_.@:/~-][#$%>] ?$")


@dataclass
class SessionTarget:
    command: list[str]
    env: dict[str, str]
    detector: "PromptDetector | None"


@dataclass
class TurnResult:
    output: str
    prompt: str
    exit_code: int | None


class PromptDetector:
    def __init__(self, prompt_re: re.Pattern[str]) -> None:
        self.prompt_re = prompt_re

    def detect(self, text: str) -> str:
        for line in reversed(text.splitlines()):
            if line.strip() and self.prompt_re.match(line.rstrip()):
                return line
        return ""


def resolve_target(command_text: str | None) -> SessionTarget:
    if command_text:
        command = shlex.split(command_text, posix=(os.name != "nt"))
    else:
        command = default_command()
    detector = build_boundary_detector(command)
    return SessionTarget(command=command, env={}, detector=detector)


def default_command() -> list[str]:
    if os.name == "nt":
        return ["pwsh", "-NoLogo"]
    shell = os.environ.get("SHELL", "/bin/bash")
    return [shell, "-i"]


def build_boundary_detector(command: list[str]) -> PromptDetector | None:
    if os.name == "nt":
        return None
    executable = Path(command[0]).name
    if executable not in {"bash", "zsh", "sh"}:
        return None
    return PromptDetector(prompt_re=SHELL_PROMPT_RE)


def apply_boundary_detectors(target: SessionTarget) -> SessionTarget:
    return target


def detect_hard_boundary(detector: PromptDetector | None, frame: Frame) -> tuple[str, str]:
    text = frame.text
    prompt = detector.detect(text) if detector is not None else ""
    return text, prompt


def detect_initial_boundary(detector: PromptDetector | None, text: str) -> str:
    return detector.detect(text) if detector is not None else ""


def read_turn(
    bridge: PTYBridge,
    detector: PromptDetector | None,
    current_prompt: str,
    expect_prompt: bool = False,
) -> TurnResult:
    chunks: list[str] = []

    while True:
        frame = bridge.read_frame()
        text = frame.text
        prompt = ""
        if detector is not None:
            text, prompt = detect_hard_boundary(detector, frame)
            current_prompt = prompt or current_prompt
        if text:
            chunks.append(text)
            if detector is not None and prompt:
                break
        if frame.reason == "eof":
            return TurnResult(
                output="\n".join(part for part in chunks if part.strip()),
                prompt=current_prompt,
                exit_code=bridge.wait(),
            )
        if frame.reason == "idle":
            if detector is not None and not prompt:
                if expect_prompt:
                    continue
                if not any(part.strip() for part in chunks):
                    continue
            break
    return TurnResult(
        output="\n".join(part for part in chunks if part.strip()),
        prompt=current_prompt,
        exit_code=None,
    )
