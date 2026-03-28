from __future__ import annotations

from dataclasses import dataclass
import re


ANSI_CSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
ANSI_OSC_RE = re.compile(r"\x1b\][^\x07]*(?:\x07|\x1b\\)")
CONTROL_LINE_RE = re.compile(r"^__LLM_TTY_(TELL)__:(.*)$")


@dataclass
class Frame:
    text: str
    reason: str
    raw_bytes: int


def strip_ansi(text: str) -> str:
    text = ANSI_OSC_RE.sub("", text)
    return ANSI_CSI_RE.sub("", text)


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = strip_ansi(text)
    return text


def parse_control_lines(text: str) -> tuple[list[tuple[str, str]], str]:
    controls: list[tuple[str, str]] = []
    kept: list[str] = []
    for line in text.splitlines():
        match = CONTROL_LINE_RE.match(line)
        if match:
            controls.append((match.group(1), match.group(2)))
        else:
            kept.append(line)
    return controls, "\n".join(kept)
