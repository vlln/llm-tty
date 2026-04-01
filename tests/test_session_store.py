from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from llm_tty.session_store import SessionStore


class SessionStoreTest(unittest.TestCase):
    def test_replace_context_archives_previous_context_before_rewriting(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "session-store-test")
            session_store.append_context("system", "system")
            session_store.append_context("user", "before")

            session_store.replace_context([{"role": "system", "content": "system"}, {"role": "user", "content": "after"}])

            archived_paths = sorted(session_store.trajectory_dir.glob("context-*.jsonl"))
            self.assertEqual(len(archived_paths), 1)
            archived_text = archived_paths[0].read_text(encoding="utf-8")
            current_text = session_store.context_path.read_text(encoding="utf-8")

        self.assertIn('"content": "before"', archived_text)
        self.assertIn('"content": "after"', current_text)


if __name__ == "__main__":
    unittest.main()
