from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from llm_tty.context import ContextManager
from llm_tty.session_store import SessionStore


class ContextManagerTest(unittest.TestCase):
    def test_compaction_keeps_first_user_task_as_anchor(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "context-test")
            context = ContextManager(
                summarize_fn=lambda msgs: "compressed",
                should_compact_fn=lambda msgs: True,
                session_store=session_store,
                initial_messages=[{"role": "system", "content": "system"}],
                keep_last_messages=1,
            )
            context.append("user", "original task")
            context.append("assistant", "step 1")
            context.append("user", "step 2")

            context.compact_if_needed()
            messages = context.messages()

        self.assertEqual(messages[0], {"role": "system", "content": "system"})
        self.assertEqual(messages[1], {"role": "user", "content": "original task"})
        self.assertEqual(messages[2], {"role": "user", "content": "[Summary]\ncompressed"})
        self.assertEqual(messages[3], {"role": "user", "content": "step 2"})

    def test_compaction_archives_previous_context_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "context-test")
            context = ContextManager(
                summarize_fn=lambda msgs: "compressed",
                should_compact_fn=lambda msgs: True,
                session_store=session_store,
                initial_messages=[{"role": "system", "content": "system"}],
                keep_last_messages=1,
            )
            context.append("user", "original task")
            context.append("assistant", "step 1")
            context.append("user", "step 2")

            context.compact_if_needed()
            archived_paths = sorted(session_store.trajectory_dir.glob("context-*.jsonl"))
            archived_text = archived_paths[0].read_text(encoding="utf-8")

        self.assertEqual(len(archived_paths), 1)
        self.assertIn('"content": "step 1"', archived_text)


if __name__ == "__main__":
    unittest.main()
