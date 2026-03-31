from __future__ import annotations

import argparse
import unittest

from swebench_harness.paths import eval_report_dir
from swebench_harness.official_eval import build_command


class SwebenchOfficialEvalTest(unittest.TestCase):
    def test_build_command_forwards_optional_args(self) -> None:
        args = argparse.Namespace(
            dataset_name="princeton-nlp/SWE-bench_Lite",
            split="test",
            predictions_path="/tmp/predictions.jsonl",
            instance_id=["demo__1"],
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

    def test_build_command_defaults_report_dir_under_harness_runtime(self) -> None:
        args = argparse.Namespace(
            dataset_name="princeton-nlp/SWE-bench_Lite",
            split="test",
            predictions_path="/tmp/predictions.jsonl",
            instance_id=[],
            run_id="strict-demo",
            max_workers="1",
            timeout=None,
            namespace=None,
            report_dir=None,
            cache_level=None,
            clean=None,
            force_rebuild=None,
        )

        command = build_command(args)

        self.assertIn("--report_dir", command)
        self.assertIn(str(eval_report_dir("strict-demo")), command)


if __name__ == "__main__":
    unittest.main()
