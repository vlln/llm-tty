from __future__ import annotations

from dataclasses import dataclass
import os
import re
import shlex

from .pty_bridge import Frame, PTYBridge


HARD_BOUNDARY_PATTERNS = [
    re.compile(r"^[^\n]*[A-Za-z0-9_.@:/~-][#$%>] ?$"),
    re.compile(r"^>>> ?$"),
    re.compile(r"^\.\.\. ?$"),
    re.compile(r"^> ?$"),
    re.compile(r"^\.\.\. ?$"),
    re.compile(r"^sqlite> ?$"),
    re.compile(r"^\s*\.\.\.> ?$"),
    re.compile(r"^[^>\n]+=> ?$"),
    re.compile(r"^[^>\n]+-> ?$"),
    re.compile(r"^mysql> ?$"),
    re.compile(r"^    -> ?$"),
    re.compile(r"^PS .+> ?$"),
    re.compile(r"^[A-Za-z]:\\.*> ?$"),
    re.compile(r"^\(gdb\) ?$"),
    re.compile(r"^irb\(.*\):\d+:\d+[>*\"] ?$"),
]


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
    def __init__(self, patterns: list[re.Pattern[str]]) -> None:
        self.patterns = patterns

    def detect(self, text: str) -> str:
        for line in reversed(text.splitlines()):
            stripped = line.rstrip()
            if not stripped:
                continue
            for pattern in self.patterns:
                if pattern.match(stripped):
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
    return PromptDetector(patterns=HARD_BOUNDARY_PATTERNS)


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
