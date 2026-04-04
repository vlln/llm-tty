from __future__ import annotations

import argparse
import tempfile
import unittest
from pathlib import Path

from swebench_harness.official_eval import build_command, load_prediction_records


class SwebenchOfficialEvalTest(unittest.TestCase):
    def test_build_command_forwards_optional_args(self) -> None:
        args = argparse.Namespace(
            dataset_name="princeton-nlp/SWE-bench_Lite",
            split="test",
            predictions_path="/tmp/predictions.jsonl",
            instance_id=["demo__1", "demo__2"],
            run_id="strict-demo",
            max_workers="1",
            timeout="900",
            namespace="none",
            report_dir="/tmp/reports",
            cache_level="env",
            clean="false",
            force_rebuild="true",
        )

        command = build_command(args)

        self.assertIn("--namespace", command)
        self.assertIn("none", command)
        self.assertIn("--report_dir", command)
        self.assertIn("/tmp/reports", command)
        self.assertIn("--timeout", command)
        self.assertIn("900", command)
        self.assertIn("--instance_ids", command)
        self.assertIn("demo__1", command)
        self.assertIn("demo__2", command)
        self.assertEqual(command.count("--instance_ids"), 1)

    def test_load_prediction_records_returns_empty_for_empty_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "predictions.jsonl"
            path.write_text("", encoding="utf-8")
            self.assertEqual(load_prediction_records(path), [])


if __name__ == "__main__":
    unittest.main()
