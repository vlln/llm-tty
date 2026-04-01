from __future__ import annotations

from typing import Callable

from .session_store import SessionStore


class ContextManager:
    def __init__(
        self,
        summarize_fn: Callable[[list[dict[str, str]]], str],
        session_store: SessionStore,
        initial_messages: list[dict[str, str]],
        initial_messages_persisted: bool = False,
        threshold_chars: int = 24_000,
        keep_last_messages: int = 8,
    ) -> None:
        self._summarize_fn = summarize_fn
        self._threshold_chars = threshold_chars
        self._keep_last_messages = keep_last_messages
        self._session_store = session_store
        self._messages: list[dict[str, str]] = []
        self._anchor_count = max(1, len(initial_messages))
        self._first_user_pinned = any(msg["role"] == "user" for msg in initial_messages[: self._anchor_count])
        if initial_messages_persisted:
            self._messages = [{"role": msg["role"], "content": msg["content"]} for msg in initial_messages if msg["content"].strip()]
        else:
            for msg in initial_messages:
                self.append(msg["role"], msg["content"])

    def messages(self) -> list[dict[str, str]]:
        return list(self._messages)

    def append(self, role: str, text: str) -> None:
        if text.strip():
            self._messages.append({"role": role, "content": text})
            if role == "user" and not self._first_user_pinned and len(self._messages) == self._anchor_count + 1:
                self._anchor_count += 1
                self._first_user_pinned = True
            self._session_store.append_context(role, text)

    def compact_if_needed(self) -> None:
        if sum(len(msg["content"]) for msg in self._messages) <= self._threshold_chars:
            return
        if len(self._messages) <= self._keep_last_messages + 2:
            return

        middle = self._messages[self._anchor_count : -self._keep_last_messages]
        summary = self._summarize_fn(middle)
        self._messages = [
            *self._messages[: self._anchor_count],
            {"role": "user", "content": f"[Summary]\n{summary}"},
            *self._messages[-self._keep_last_messages :],
        ]
        self._session_store.replace_context(self._messages)
