from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def generate_session_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


class SessionStore:
    def __init__(self, root_dir: Path, session_id: str) -> None:
        self.root_dir = root_dir
        self.session_id = session_id
        self.session_dir = root_dir / session_id
        self.trajectory_dir = self.session_dir / "trajectory"
        self.trajectory_dir.mkdir(parents=True, exist_ok=True)
        self.events_path = self.session_dir / "events.jsonl"
        self.context_path = self.trajectory_dir / "context.jsonl"
        self.events_path.touch()
        self.context_path.touch()

    def append_event(self, event_type: str, data: dict[str, object]) -> None:
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "type": event_type,
            "data": data,
        }
        with self.events_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    def append_context_message(self, role: str, content: str) -> None:
        self.append_event("context.message", {"role": role, "text": content})
        with self.context_path.open("a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "role": role,
                        "content": content,
                        "ts": datetime.now(timezone.utc).isoformat(),
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )

    def reset_context(self, messages: list[dict[str, str]]) -> None:
        self.append_event("context.reset", {"messages": messages})
        with self.context_path.open("w", encoding="utf-8") as fh:
            for message in messages:
                fh.write(
                    json.dumps(
                        {
                            "role": message["role"],
                            "content": message["content"],
                            "ts": datetime.now(timezone.utc).isoformat(),
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
