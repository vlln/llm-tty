from __future__ import annotations

from dataclasses import dataclass, field
import re


ANSI_CSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
ANSI_OSC_RE = re.compile(r"\x1b\][^\x07]*(?:\x07|\x1b\\)")


@dataclass
class ControlEvent:
    kind: str
    message: str


@dataclass
class Frame:
    text: str
    reason: str
    control_events: list[ControlEvent] = field(default_factory=list)


def strip_ansi(text: str) -> str:
    text = ANSI_OSC_RE.sub("", text)
    return ANSI_CSI_RE.sub("", text)


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = strip_ansi(text)
    return text
