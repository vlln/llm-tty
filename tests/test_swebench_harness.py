from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from swebench_harness.run_instance import build_prediction_record, build_task_prompt, git_diff


class SwebenchHarnessTest(unittest.TestCase):
    def test_build_task_prompt_wraps_problem_statement_as_report_context(self) -> None:
        prompt = build_task_prompt("Fix the failing parser edge case.")

        self.assertIn("TASK CONTEXT", prompt)
        self.assertIn("Treat it as evidence about the bug", prompt)
        self.assertIn("PROBLEM REPORT", prompt)
        self.assertTrue(prompt.endswith("Fix the failing parser edge case."))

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
        self.assertIn('"submit_mode":"shell_block"', docker_launcher)
        self.assertIn('exec tell "__LLM_TTY_ESCAPE__"', docker_launcher)
        self.assertIn('LLM_TTY_TELL_HELPER_B64', docker_launcher)
        self.assertIn('export PS1="[\\\\t] \\\\u@\\\\h:\\\\w\\\\$ "', docker_launcher)
        self.assertIn("Do not output markdown", system_prompt)


if __name__ == "__main__":
    unittest.main()
