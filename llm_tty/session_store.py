from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
import re


SNAPSHOT_RE = re.compile(r"^context-(\d{4})\.jsonl$")


def generate_session_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


class SessionStore:
    def __init__(self, root_dir: Path, session_id: str) -> None:
        self.root_dir = root_dir
        self.session_id = session_id
        self.session_dir = root_dir / session_id
        self.trajectory_dir = self.session_dir / "trajectory"
        self.trajectory_dir.mkdir(parents=True, exist_ok=True)
        self.context_path = self.trajectory_dir / "context.jsonl"
        self._snapshot_index = self._detect_snapshot_index()

    def append_message(self, role: str, content: str) -> None:
        record = {
            "role": role,
            "content": content,
            "ts": datetime.now(timezone.utc).isoformat(),
        }
        with self.context_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    def rotate_context(self, messages: list[dict[str, str]]) -> None:
        if self.context_path.exists():
            self._snapshot_index += 1
            archived = self.trajectory_dir / f"context-{self._snapshot_index:04d}.jsonl"
            self.context_path.rename(archived)
        with self.context_path.open("w", encoding="utf-8") as fh:
            for message in messages:
                record = {
                    "role": message["role"],
                    "content": message["content"],
                    "ts": datetime.now(timezone.utc).isoformat(),
                }
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    def load_messages(self) -> list[dict[str, str]]:
        if not self.context_path.exists():
            return []
        messages: list[dict[str, str]] = []
        with self.context_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                record = json.loads(line)
                messages.append({"role": str(record["role"]), "content": str(record["content"])})
        return messages

    def list_sessions(self) -> list[str]:
        if not self.root_dir.exists():
            return []
        session_ids = [path.name for path in self.root_dir.iterdir() if path.is_dir()]
        return sorted(session_ids, reverse=True)

    def _detect_snapshot_index(self) -> int:
        if not self.trajectory_dir.exists():
            return 0
        highest = 0
        for path in self.trajectory_dir.iterdir():
            match = SNAPSHOT_RE.match(path.name)
            if match:
                highest = max(highest, int(match.group(1)))
        return highest
