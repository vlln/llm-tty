from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from queue import Queue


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
        self.event_queue: Queue[dict[str, object]] = Queue()

    def load_events(self) -> list[dict[str, object]]:
        return self._load_jsonl(self.events_path)

    def load_context(self) -> list[dict[str, str]]:
        records = self._load_jsonl(self.context_path)
        messages: list[dict[str, str]] = []
        for record in records:
            role = record.get("role")
            content = record.get("content")
            if isinstance(role, str) and isinstance(content, str):
                messages.append({"role": role, "content": content})
        return messages

    def append_event(self, event_type: str, data: dict[str, object]) -> None:
        event = {"ts": self._timestamp(), "type": event_type, "data": data}
        self._append_jsonl(self.events_path, event)
        self.event_queue.put(event)

    def append_context(self, role: str, content: str) -> None:
        self._append_jsonl(self.context_path, self._context_record(role, content))

    def replace_context(self, messages: list[dict[str, str]]) -> None:
        self._archive_context_if_present()
        with self.context_path.open("w", encoding="utf-8") as fh:
            for message in messages:
                fh.write(json.dumps(self._context_record(message["role"], message["content"]), ensure_ascii=False) + "\n")

    @staticmethod
    def _timestamp() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _append_jsonl(path: Path, record: dict[str, object]) -> None:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    @staticmethod
    def _load_jsonl(path: Path) -> list[dict[str, object]]:
        records: list[dict[str, object]] = []
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                record = json.loads(line)
                if isinstance(record, dict):
                    records.append(record)
        return records

    @classmethod
    def _context_record(cls, role: str, content: str) -> dict[str, str]:
        return {"role": role, "content": content, "ts": cls._timestamp()}

    def _archive_context_if_present(self) -> None:
        if self.context_path.stat().st_size == 0:
            return
        archived_path = self.trajectory_dir / f"context-{generate_session_id()}.jsonl"
        self.context_path.rename(archived_path)
        self.context_path.touch()
