from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from swebench_harness.run_instance import build_prediction_record, build_task_prompt, git_diff


class SwebenchHarnessTest(unittest.TestCase):
    def test_build_task_prompt_includes_escape_and_problem_statement(self) -> None:
        prompt = build_task_prompt("Fix the failing parser edge case.")

        self.assertIn("call escape immediately", prompt)
        self.assertIn("Fix the failing parser edge case.", prompt)
        self.assertIn("final answer must be reflected in the current repository worktree", prompt)
        self.assertIn("Do not output markdown", prompt)

    def test_build_prediction_record_matches_swebench_shape(self) -> None:
        record = build_prediction_record(
            instance_id="repo__issue-1",
            model_name_or_path="llm-tty-test",
            patch="diff --git a/a b/a\n",
        )

        self.assertEqual(
            json.loads(json.dumps(record)),
            {
                "instance_id": "repo__issue-1",
                "model_name_or_path": "llm-tty-test",
                "model_patch": "diff --git a/a b/a\n",
            },
        )

    def test_git_diff_returns_repo_patch(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo = Path(tmpdir) / "repo"
            repo.mkdir()
            subprocess.run(["git", "-C", str(repo), "init"], check=True, capture_output=True, text=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test User"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], check=True)
            target = repo / "sample.txt"
            target.write_text("before\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "sample.txt"], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True, capture_output=True, text=True)

            target.write_text("after\n", encoding="utf-8")

            patch = git_diff(repo)

        self.assertIn("diff --git a/sample.txt b/sample.txt", patch)
        self.assertIn("+after", patch)

    def test_start_swebench_escape_uses_silent_sentinel(self) -> None:
        docker_launcher = Path("/home/vlln/Project/llm-tty/swebench_harness/start-swebench-docker.sh").read_text(encoding="utf-8")
        system_prompt = Path("/home/vlln/Project/llm-tty/swebench_harness/SYSTEM.md").read_text(encoding="utf-8")

        self.assertIn('"display_name":"swebench-docker"', docker_launcher)
        self.assertIn('exec tell "__LLM_TTY_ESCAPE__"', docker_launcher)
        self.assertIn('LLM_TTY_TELL_HELPER_B64', docker_launcher)
        self.assertIn("Do not output markdown", system_prompt)


if __name__ == "__main__":
    unittest.main()
