from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from swebench_harness.prepare_instance import dataset_alias, write_agent_inputs


class SwebenchPrepareTest(unittest.TestCase):
    def test_dataset_alias_normalizes_name(self) -> None:
        self.assertEqual(dataset_alias("princeton-nlp/SWE-bench_Lite"), "SWE_bench_Lite")

    def test_write_agent_inputs_separates_agent_and_eval_metadata(self) -> None:
        instance = {
            "instance_id": "demo__1",
            "repo": "demo/repo",
            "base_commit": "abc123",
            "problem_statement": "Fix the bug.",
            "test_patch": "diff --git ...",
            "FAIL_TO_PASS": "[\"test_bug\"]",
            "PASS_TO_PASS": "[\"test_ok\"]",
            "patch": "gold patch",
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            write_agent_inputs(instance=instance, output_dir=out)
            agent = json.loads((out / "agent_input.json").read_text(encoding="utf-8"))
            eval_meta = json.loads((out / "eval_metadata.json").read_text(encoding="utf-8"))
            problem_text = (out / "problem_statement.txt").read_text(encoding="utf-8")

        self.assertEqual(set(agent.keys()), {"instance_id", "repo", "base_commit", "problem_statement"})
        self.assertIn("test_patch", eval_meta)
        self.assertNotIn("test_patch", agent)
        self.assertEqual(problem_text, "Fix the bug.\n")


if __name__ == "__main__":
    unittest.main()
