from __future__ import annotations

from typing import Callable

from .session_store import SessionStore


class ContextManager:
    def __init__(
        self,
        summarize_fn: Callable[[list[dict[str, str]]], str],
        session_store: SessionStore,
        initial_messages: list[dict[str, str]],
        threshold_chars: int = 24_000,
        keep_last_messages: int = 8,
        persist_initial_messages: bool = False,
    ) -> None:
        self._summarize_fn = summarize_fn
        self._threshold_chars = threshold_chars
        self._keep_last_messages = keep_last_messages
        self._session_store = session_store
        self._messages = list(initial_messages)
        self._anchor_count = max(1, len(initial_messages))
        if persist_initial_messages:
            for message in self._messages:
                self._session_store.append_message(message["role"], message["content"])

    def build_messages(self) -> list[dict[str, str]]:
        return list(self._messages)

    def append_tty_output(self, frame_text: str) -> None:
        if frame_text.strip():
            message = {"role": "user", "content": frame_text}
            self._messages.append(message)
            self._session_store.append_message(message["role"], message["content"])

    def append_assistant_text(self, text: str) -> None:
        if text.strip():
            message = {"role": "assistant", "content": text}
            self._messages.append(message)
            self._session_store.append_message(message["role"], message["content"])

    def append_human_text(self, text: str) -> None:
        if text.strip():
            message = {"role": "user", "content": text}
            self._messages.append(message)
            self._session_store.append_message(message["role"], message["content"])

    def compact_if_needed(self) -> None:
        if self._char_count() <= self._threshold_chars:
            return
        if len(self._messages) <= self._keep_last_messages + 2:
            return

        middle = self._messages[self._anchor_count : -self._keep_last_messages]
        summary = self._summarize_fn(middle)
        self._messages = [
            *self._messages[: self._anchor_count],
            {"role": "user", "content": f"[历史摘要]\n{summary}"},
            *self._messages[-self._keep_last_messages :],
        ]
        self._session_store.rotate_context(self._messages)

    def _char_count(self) -> int:
        return sum(len(message["content"]) for message in self._messages)
