from __future__ import annotations

import json
import unittest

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


if __name__ == "__main__":
    unittest.main()
