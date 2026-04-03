from __future__ import annotations

import argparse
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from swebench_harness.run_pipeline import (
    build_official_eval_command,
    build_paths,
    build_run_instance_command,
    default_work_dir,
    has_empty_model_patch,
    main as run_pipeline_main,
    write_manifest,
)


class SwebenchPipelineTest(unittest.TestCase):
    def test_default_work_dir_uses_runs_subdir(self) -> None:
        with patch("swebench_harness.run_pipeline.datetime") as mock_datetime:
            mock_datetime.now.return_value.strftime.return_value = "20260403-123456"
            work_dir = default_work_dir("demo__1")

        expected = Path("/home/vlln/Project/llm-tty/swebench_harness/runs/demo__1-20260403-123456")
        self.assertEqual(work_dir, expected)

    def test_build_paths_keeps_expected_artifacts(self) -> None:
        paths = build_paths("demo__1", "/tmp/demo-run")
        self.assertEqual(paths["problem_statement"], Path("/tmp/demo-run/problem_statement.txt"))
        self.assertEqual(paths["patch"], Path("/tmp/demo-run/model.patch"))
        self.assertEqual(paths["prediction"], Path("/tmp/demo-run/prediction.json"))
        self.assertEqual(paths["manifest"], Path("/tmp/demo-run/manifest.json"))

    def test_build_run_instance_command_uses_container_name(self) -> None:
        args = argparse.Namespace(instance_id="demo__1", model_name="demo-model")
        paths = build_paths("demo__1", "/tmp/demo-run")
        command = build_run_instance_command(args, paths, "demo-container")

        self.assertIn("--container-name", command)
        self.assertIn("demo-container", command)
        self.assertIn("--predictions-output", command)
        self.assertIn(str(paths["prediction"]), command)

    def test_build_official_eval_command_forwards_cache_controls(self) -> None:
        args = argparse.Namespace(
            dataset_name="princeton-nlp/SWE-bench_Lite",
            split="test",
            instance_id="demo__1",
            run_id="strict-demo",
            max_workers="1",
            timeout="900",
            cache_level="instance",
            clean="false",
            force_rebuild="true",
            official_arg=["--namespace", "none"],
        )
        paths = build_paths("demo__1", "/tmp/demo-run")

        command = build_official_eval_command(args, paths)

        self.assertIn("--cache-level", command)
        self.assertIn("instance", command)
        self.assertIn("--clean", command)
        self.assertIn("false", command)
        self.assertIn("--force-rebuild", command)
        self.assertIn("true", command)
        self.assertIn("--namespace", command)
        self.assertIn("none", command)

    def test_write_manifest_records_instance_runtime(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            paths = build_paths("demo__1", tmpdir)
            instance = {
                "instance_id": "demo__1",
                "repo": "demo/repo",
                "base_commit": "abc123",
            }
            image_keys = {
                "base_image": "base:latest",
                "env_image": "env:latest",
                "instance_image": "instance:latest",
            }

            with patch("swebench_harness.run_pipeline.get_test_spec") as mock_spec:
                mock_spec.return_value.install_repo_script = "python -m pip install -e ."
                write_manifest(
                    paths=paths,
                    instance=instance,
                    image_keys=image_keys,
                    container_name="demo-container",
                    dataset_name="princeton-nlp/SWE-bench_Lite",
                    split="test",
                )

            payload = json.loads(paths["manifest"].read_text(encoding="utf-8"))
            self.assertEqual(payload["official_instance_image"], "instance:latest")
            self.assertEqual(payload["instance_container_name"], "demo-container")
            self.assertEqual(payload["container_workdir"], "/testbed")

    def test_has_empty_model_patch_checks_prediction_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            paths = build_paths("demo__1", tmpdir)
            paths["prediction"].write_text(json.dumps({"model_patch": ""}), encoding="utf-8")
            self.assertTrue(has_empty_model_patch(paths))

    def test_main_runs_agent_then_eval_and_cleans_up_container(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            instance = {
                "instance_id": "demo__1",
                "repo": "demo/repo",
                "base_commit": "abc123",
                "problem_statement": "Fix demo bug",
            }
            argv = [
                "run_pipeline.py",
                "--instance-id",
                "demo__1",
                "--work-dir",
                tmpdir,
                "--run-id",
                "demo-run",
            ]
            with patch("sys.argv", argv), patch("swebench_harness.run_pipeline.fetch_instance", return_value=instance), patch(
                "swebench_harness.run_pipeline.ensure_instance_container",
                return_value=("demo-container", {"base_image": "base:latest", "env_image": "env:latest", "instance_image": "instance:latest"}),
            ), patch("swebench_harness.run_pipeline.get_test_spec") as mock_spec, patch(
                "swebench_harness.run_pipeline.subprocess.run"
            ) as mock_run, patch("swebench_harness.run_pipeline.remove_container") as mock_remove:
                mock_spec.return_value.install_repo_script = "python -m pip install -e ."
                Path(tmpdir, "model.patch").write_text("diff --git a/a b/a\n", encoding="utf-8")
                Path(tmpdir, "prediction.json").write_text(
                    json.dumps({"instance_id": "demo__1", "model_name_or_path": "demo", "model_patch": "diff --git a/a b/a\n"}),
                    encoding="utf-8",
                )
                mock_run.return_value.returncode = 0

                exit_code = run_pipeline_main()

            self.assertEqual(exit_code, 0)
            self.assertEqual(mock_run.call_count, 3)
            mock_remove.assert_called_once_with("demo-container")


if __name__ == "__main__":
    unittest.main()
