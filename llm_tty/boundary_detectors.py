from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass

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
        command = ["pwsh", "-NoLogo"] if os.name == "nt" else [os.environ.get("SHELL", "/bin/bash"), "-i"]
    return SessionTarget(command=command, env={})
