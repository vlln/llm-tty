from __future__ import annotations

import argparse
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from swebench_harness.run_pipeline import (
    build_official_eval_command,
    build_paths,
    build_prepare_command,
    build_run_instance_command,
    main as run_pipeline_main,
)


class SwebenchPipelineTest(unittest.TestCase):
    def test_build_paths_defaults_to_tmp_instance_dir(self) -> None:
        paths = build_paths("demo__1", None)
        self.assertEqual(paths["work_dir"], Path("/tmp/demo__1"))
        self.assertEqual(paths["prediction"], Path("/tmp/demo__1/prediction.json"))

    def test_build_commands_include_expected_arguments(self) -> None:
        args = argparse.Namespace(
            instance_id="demo__1",
            work_dir="/tmp/demo",
            dataset_name="princeton-nlp/SWE-bench_Lite",
            split="test",
            image="python:3.10-slim",
            model_name="demo-model",
            run_id="demo-run",
            max_workers="1",
            timeout="900",
            namespace="none",
            report_dir="/tmp/reports",
            cache_level="env",
            clean="false",
            force_rebuild="true",
            skip_eval=False,
        )
        paths = build_paths(args.instance_id, args.work_dir)

        prepare = build_prepare_command(args, paths)
        run_instance = build_run_instance_command(args, paths)
        official = build_official_eval_command(args, paths)

        self.assertIn("--output-dir", prepare)
        self.assertIn(str(paths["work_dir"]), prepare)
        self.assertIn("--predictions-output", run_instance)
        self.assertIn(str(paths["prediction"]), run_instance)
        self.assertIn("--namespace", official)
        self.assertIn("none", official)
        self.assertIn("--report-dir", official)
        self.assertIn("/tmp/reports", official)

    def test_main_runs_prepare_agent_and_jsonl_when_skip_eval(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch(
                "sys.argv",
                [
                    "run_pipeline.py",
                    "--instance-id",
                    "demo__1",
                    "--work-dir",
                    tmpdir,
                    "--skip-eval",
                ],
            ), patch("swebench_harness.run_pipeline.run_command", side_effect=[0, 0, 0]) as run_command:
                exit_code = run_pipeline_main()

        self.assertEqual(exit_code, 0)
        self.assertEqual(run_command.call_count, 3)


if __name__ == "__main__":
    unittest.main()
