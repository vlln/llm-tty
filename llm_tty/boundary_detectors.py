from __future__ import annotations

import re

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
