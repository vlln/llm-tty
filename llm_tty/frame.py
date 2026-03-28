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


def normalize_text(text: str, prompt: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = strip_ansi(text)
    return text


def is_progress_line(line: str) -> bool:
    return "%" in line and any(token in line for token in ("[", "]", "=", ">", "#"))


def compress_output(text: str) -> str:
    lines = text.splitlines()
    if not lines:
        return ""

    if len(lines) >= 3 and sum(is_progress_line(line) for line in lines[-5:]) >= 2:
        return "\n".join(lines[-3:])

    if len(lines) <= 80:
        return "\n".join(lines)

    omitted = len(lines) - 40
    return "\n".join(
        [*lines[:20], f"[... {omitted} lines omitted ...]", *lines[-20:]]
    )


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
