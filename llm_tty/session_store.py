from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def generate_session_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


class SessionStore:
    def __init__(self, root_dir: Path, session_id: str) -> None:
        self.session_dir = root_dir / session_id
        self.trajectory_dir = self.session_dir / "trajectory"
        self.trajectory_dir.mkdir(parents=True, exist_ok=True)
        self.events_path = self.session_dir / "events.jsonl"
        self.context_path = self.trajectory_dir / "context.jsonl"
        self.events_path.touch()
        self.context_path.touch()

    def append_event(self, event_type: str, data: dict[str, object]) -> None:
        self._append_jsonl(
            self.events_path,
            {
                "ts": self._timestamp(),
                "type": event_type,
                "data": data,
            },
        )

    def append_context(self, role: str, content: str) -> None:
        self._append_jsonl(
            self.context_path,
            {
                "role": role,
                "content": content,
                "ts": self._timestamp(),
            },
        )

    def replace_context(self, messages: list[dict[str, str]]) -> None:
        with self.context_path.open("w", encoding="utf-8") as fh:
            for message in messages:
                fh.write(
                    json.dumps(
                        {
                            "role": message["role"],
                            "content": message["content"],
                            "ts": self._timestamp(),
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )

    @staticmethod
    def _timestamp() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _append_jsonl(path: Path, record: dict[str, object]) -> None:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
