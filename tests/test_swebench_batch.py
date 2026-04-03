from __future__ import annotations

import argparse
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from swebench_harness.run_batch import (
    InstanceSourceConfig,
    apply_explicit_instance_ids,
    build_official_eval_command,
    build_paths,
    load_instances,
    parse_slice,
    resolve_eval_dataset_name,
    summarize,
)


class SwebenchBatchTest(unittest.TestCase):
    def test_parse_slice_supports_python_style(self) -> None:
        self.assertEqual(parse_slice("1:5:2"), slice(1, 5, 2))
        self.assertEqual(parse_slice(""), slice(None))

    def test_load_instances_for_swe_bench_applies_filter_and_slice(self) -> None:
        rows = [
            {"instance_id": "a__1", "repo": "a", "problem_statement": "one"},
            {"instance_id": "a__2", "repo": "a", "problem_statement": "two"},
            {"instance_id": "b__1", "repo": "b", "problem_statement": "three"},
        ]
        source = InstanceSourceConfig(type="swe_bench", subset="lite", split="dev", filter="a__.*", slice="0:1")
        with patch("swebench_harness.run_batch.load_dataset_rows", return_value=rows):
            selected = load_instances(source)
        self.assertEqual([row["instance_id"] for row in selected], ["a__1"])

    def test_apply_explicit_instance_ids_filters_after_loading(self) -> None:
        rows = [{"instance_id": "a__1"}, {"instance_id": "a__2"}]
        selected = apply_explicit_instance_ids(rows, ["a__2"])
        self.assertEqual([row["instance_id"] for row in selected], ["a__2"])

    def test_resolve_eval_dataset_name_for_swe_bench(self) -> None:
        source = InstanceSourceConfig(type="swe_bench", subset="lite", split="dev")
        self.assertEqual(resolve_eval_dataset_name(source), "princeton-nlp/SWE-Bench_Lite")

    def test_build_official_eval_command_uses_batch_predictions(self) -> None:
        args = argparse.Namespace(
            instances_type="swe_bench",
            instances_subset="lite",
            instances_path_override=None,
            instances_dataset_name=None,
            instances_split="dev",
            instances_path=None,
            instances_filter=".*",
            instances_slice="",
            instances_shuffle=False,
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

    def test_build_paths_uses_instance_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            paths = build_paths(Path(tmpdir), "demo__1")
            self.assertEqual(paths["work_dir"], Path(tmpdir) / "demo__1")
            self.assertEqual(paths["prediction"], Path(tmpdir) / "demo__1" / "prediction.json")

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

    def test_load_instances_from_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "instances.json"
            path.write_text(json.dumps([{"instance_id": "x__1", "problem_statement": "demo"}]), encoding="utf-8")
            source = InstanceSourceConfig(type="file", path=str(path))
            rows = load_instances(source)
        self.assertEqual(rows[0]["instance_id"], "x__1")


if __name__ == "__main__":
    unittest.main()
