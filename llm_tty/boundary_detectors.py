from __future__ import annotations

from dataclasses import dataclass
import os
import re
import shlex

from .pty_bridge import PTYBridge


HARD_BOUNDARY_PATTERNS = [
    re.compile(r"^[^\n]*[A-Za-z0-9_.@:/~-][#$%>] ?$"),
    re.compile(r"^>>> ?$"),
    re.compile(r"^sqlite> ?$"),
    re.compile(r"^[^>\n]+=> ?$"),
    re.compile(r"^mysql> ?$"),
    re.compile(r"^PS .+> ?$"),
    re.compile(r"^[A-Za-z]:\\.*> ?$"),
    re.compile(r"^\(gdb\) ?$"),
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


def boundary_checker_for(detector: PromptDetector | None):
    if detector is None:
        return None
    return detector.detect


def resolve_target(command_text: str | None) -> SessionTarget:
    if command_text:
        command = shlex.split(command_text, posix=(os.name != "nt"))
    else:
        command = ["pwsh", "-NoLogo"] if os.name == "nt" else [os.environ.get("SHELL", "/bin/bash"), "-i"]
    return SessionTarget(command=command, env={}, detector=PromptDetector(patterns=HARD_BOUNDARY_PATTERNS))


def read_turn(
    bridge: PTYBridge,
    detector: PromptDetector | None,
    current_prompt: str,
    expect_prompt: bool = False,
) -> TurnResult:
    chunks: list[str] = []

    while True:
        frame = bridge.read_frame(boundary_checker=boundary_checker_for(detector))
        text = frame.text
        prompt = frame.boundary
        if detector is not None and not prompt:
            prompt = detector.detect(text)
            current_prompt = prompt or current_prompt
        elif prompt:
            current_prompt = prompt
        if text:
            chunks.append(text)
            if frame.reason == "boundary":
                break
        if frame.reason == "eof":
            return TurnResult(
                output="\n".join(part for part in chunks if part.strip()),
                prompt=current_prompt,
                exit_code=bridge.wait(),
            )
        if frame.reason == "idle":
            if expect_prompt and not any(part.strip() for part in chunks):
                continue
            break
    return TurnResult(output="\n".join(part for part in chunks if part.strip()), prompt=current_prompt, exit_code=None)
