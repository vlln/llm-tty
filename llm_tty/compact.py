from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping

DEFAULT_CONTEXT_WINDOW_BY_MODEL = {
    "gpt-5.4": 1_050_000,
    "glm-4-long": 1_000_000,
    "glm-5": 128_000,
    "qwen-long": 1_000_000,
}

DEFAULT_TRIGGER_RATIO = 0.6
DEFAULT_TRIGGER_CHARS = 24_000
ESTIMATED_CHARS_PER_TOKEN = 4


@dataclass(frozen=True)
class CompactSettings:
    context_window_tokens: int | None
    trigger_ratio: float
    fallback_char_threshold: int = DEFAULT_TRIGGER_CHARS


def load_compact_settings(model: str | None, env: Mapping[str, str] | None = None) -> CompactSettings:
    source = os.environ if env is None else env
    return CompactSettings(
        context_window_tokens=resolve_context_window_tokens(model, source),
        trigger_ratio=parse_trigger_ratio(source),
    )


def resolve_context_window_tokens(model: str | None, env: Mapping[str, str] | None = None) -> int | None:
    source = os.environ if env is None else env
    raw = source.get("LLM_CONTEXT_WINDOW_TOKENS", "").strip()
    if raw:
        try:
            value = int(raw)
        except ValueError as exc:
            raise RuntimeError("LLM_CONTEXT_WINDOW_TOKENS must be a positive integer") from exc
        if value <= 0:
            raise RuntimeError("LLM_CONTEXT_WINDOW_TOKENS must be a positive integer")
        return value
    if not model:
        return None
    return DEFAULT_CONTEXT_WINDOW_BY_MODEL.get(model.strip().lower())


def parse_trigger_ratio(env: Mapping[str, str] | None = None) -> float:
    source = os.environ if env is None else env
    raw = source.get("LLM_COMPACT_TRIGGER_RATIO", "").strip()
    if not raw:
        return DEFAULT_TRIGGER_RATIO
    try:
        value = float(raw)
    except ValueError as exc:
        raise RuntimeError("LLM_COMPACT_TRIGGER_RATIO must be a number between 0 and 1") from exc
    if not (0 < value < 1):
        raise RuntimeError("LLM_COMPACT_TRIGGER_RATIO must be greater than 0 and less than 1")
    return value


def should_compact_messages(messages: list[dict[str, str]], settings: CompactSettings) -> bool:
    if settings.context_window_tokens is not None:
        estimated_tokens = estimate_message_tokens(messages)
        return estimated_tokens > int(settings.context_window_tokens * settings.trigger_ratio)
    return sum(len(msg["content"]) for msg in messages) > settings.fallback_char_threshold


def estimate_message_tokens(messages: list[dict[str, str]]) -> int:
    return sum(estimate_text_tokens(msg["content"]) for msg in messages)


def estimate_text_tokens(text: str) -> int:
    return max(1, (len(text) + ESTIMATED_CHARS_PER_TOKEN - 1) // ESTIMATED_CHARS_PER_TOKEN)
