from __future__ import annotations

import json
import unittest
from pathlib import Path

from swebench_harness.run_instance import build_prediction_record, build_task_prompt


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

    def test_start_swebench_escape_uses_silent_sentinel(self) -> None:
        docker_launcher = Path("/home/vlln/Project/llm-tty/swebench_harness/start-swebench-docker.sh").read_text(encoding="utf-8")
        system_prompt = Path("/home/vlln/Project/llm-tty/swebench_harness/SYSTEM.md").read_text(encoding="utf-8")

        self.assertIn('"display_name":"swebench-docker"', docker_launcher)
        self.assertIn('"submit_mode":"shell_block"', docker_launcher)
        self.assertIn('exec tell "__LLM_TTY_ESCAPE__"', docker_launcher)
        self.assertIn('LLM_TTY_TELL_HELPER_B64', docker_launcher)
        self.assertIn('conda activate testbed', docker_launcher)
        self.assertIn('export PS1="[\\\\t] \\\\u@\\\\h:\\\\w\\\\$ "', docker_launcher)
        self.assertIn("Do not output markdown", system_prompt)


if __name__ == "__main__":
    unittest.main()
