from __future__ import annotations

import argparse
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from swebench_harness.run_batch import (
    build_official_eval_command,
    build_paths,
    parse_slice,
    select_instances,
    summarize,
)


class SwebenchBatchTest(unittest.TestCase):
    def test_parse_slice_supports_python_style(self) -> None:
        self.assertEqual(parse_slice("1:5:2"), slice(1, 5, 2))
        self.assertEqual(parse_slice(""), slice(None))

    def test_select_instances_applies_filter_slice_and_shuffle(self) -> None:
        rows = [
            {"instance_id": "a__1", "repo": "a", "problem_statement": "one"},
            {"instance_id": "a__2", "repo": "a", "problem_statement": "two"},
            {"instance_id": "b__1", "repo": "b", "problem_statement": "three"},
        ]
        args = argparse.Namespace(
            dataset_name="demo",
            split="test",
            instance_id=[],
            instances_file=None,
            filter="a__.*",
            slice="0:1",
            shuffle=False,
            seed=0,
        )
        with patch("swebench_harness.run_batch.fetch_dataset_rows", return_value=rows):
            selected = select_instances(args)
        self.assertEqual([row["instance_id"] for row in selected], ["a__1"])

    def test_build_official_eval_command_uses_batch_predictions(self) -> None:
        args = argparse.Namespace(
            dataset_name="princeton-nlp/SWE-bench_Lite",
            split="test",
            run_id="batch-demo",
            num_workers=4,
            cache_level="instance",
            timeout="900",
            namespace="none",
            report_dir="/tmp/reports",
            clean="false",
            force_rebuild=True,
        )
        command = build_official_eval_command(args, Path("/tmp/predictions.jsonl"), ["demo__1", "demo__2"])
        self.assertIn("--predictions-path", command)
        self.assertIn("/tmp/predictions.jsonl", command)
        self.assertEqual(command.count("--instance-id"), 2)
        self.assertIn("--max-workers", command)
        self.assertIn("4", command)

    def test_build_paths_uses_batch_runs_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            paths = build_paths(Path(tmpdir), "demo__1")
            self.assertEqual(paths["work_dir"], Path(tmpdir) / "runs" / "demo__1")
            self.assertEqual(paths["prediction"], Path(tmpdir) / "runs" / "demo__1" / "prediction.json")

    def test_summarize_counts_status_and_repo(self) -> None:
        summary = summarize(
            [
                {"instance_id": "a__1", "repo": "a", "status": "completed"},
                {"instance_id": "a__2", "repo": "a", "status": "empty_patch"},
                {"instance_id": "b__1", "repo": "b", "status": "completed"},
            ]
        )
        self.assertEqual(summary["status_counts"]["completed"], 2)
        self.assertEqual(summary["repo_counts"]["a"], 2)


if __name__ == "__main__":
    unittest.main()
