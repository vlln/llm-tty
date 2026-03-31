from __future__ import annotations

import argparse
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from swebench_harness.run_pipeline import (
    build_official_eval_command,
    build_paths,
    build_prepare_command,
    build_run_instance_command,
    load_dotenv,
    read_manifest,
    print_instance_list,
    main as run_pipeline_main,
)


class SwebenchPipelineTest(unittest.TestCase):
    def test_build_paths_defaults_to_tmp_instance_dir(self) -> None:
        paths = build_paths("demo__1", None)
        self.assertEqual(paths["work_dir"], Path("/home/vlln/Project/llm-tty/swebench_harness/runs/demo__1"))
        self.assertEqual(paths["prediction"], Path("/home/vlln/Project/llm-tty/swebench_harness/runs/demo__1/prediction.json"))

    def test_build_commands_include_expected_arguments(self) -> None:
        args = argparse.Namespace(
            instance_id="demo__1",
            work_dir="/tmp/demo",
            dataset_name="princeton-nlp/SWE-bench_Lite",
            split="test",
            limit=50,
            model_name="demo-model",
            run_id="demo-run",
            max_workers="1",
            timeout="900",
            eval_mode="local-build",
            official_arg=["--report-dir", "/tmp/reports"],
            skip_eval=False,
        )
        paths = build_paths(args.instance_id, args.work_dir)

        prepare = build_prepare_command(args, paths)
        run_instance = build_run_instance_command(args, paths, "sweb.env.x86_64.demo:latest")
        official = build_official_eval_command(args, paths)

        self.assertIn("--output-dir", prepare)
        self.assertIn(str(paths["work_dir"]), prepare)
        self.assertIn("--namespace", prepare)
        self.assertIn("none", prepare)
        self.assertIn("--predictions-output", run_instance)
        self.assertIn(str(paths["prediction"]), run_instance)
        self.assertIn("sweb.env.x86_64.demo:latest", run_instance)
        self.assertIn("--namespace", official)
        self.assertIn("none", official)
        self.assertIn("--report-dir", official)
        self.assertIn("/tmp/reports", official)
        self.assertIn("--split", official)
        self.assertIn("test", official)

    def test_main_runs_prepare_agent_and_jsonl_when_skip_eval(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            manifest_path = Path(tmpdir) / "manifest.json"
            manifest_path.write_text('{"official_env_image":"sweb.env.x86_64.demo:latest"}\n', encoding="utf-8")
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
            ), patch("swebench_harness.run_pipeline.maybe_reexec_with_swebench") as mock_bootstrap, patch("swebench_harness.run_pipeline.subprocess.run") as mock_run:
                mock_run.return_value.returncode = 0
                exit_code = run_pipeline_main()

        self.assertEqual(exit_code, 0)
        mock_bootstrap.assert_called_once()
        self.assertEqual(mock_run.call_count, 3)
        run_instance_command = mock_run.call_args_list[1].args[0]
        self.assertIn("sweb.env.x86_64.demo:latest", run_instance_command)

    def test_load_dotenv_does_not_override_existing_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            dotenv = Path(tmpdir) / ".env"
            dotenv.write_text("export TEST_KEEP=from_file\nexport TEST_NEW=from_file\n", encoding="utf-8")
            with patch.dict(os.environ, {"TEST_KEEP": "existing"}, clear=False):
                load_dotenv(dotenv)
                self.assertEqual(os.environ["TEST_KEEP"], "existing")
                self.assertEqual(os.environ["TEST_NEW"], "from_file")

    def test_print_instance_list_uses_first_problem_line(self) -> None:
        rows = iter(
            [
                {
                    "instance_id": "demo__1",
                    "repo": "demo/repo",
                    "problem_statement": "First line\nSecond line",
                }
            ]
        )
        with patch("swebench_harness.run_pipeline.iter_instances", return_value=rows), patch("builtins.print") as mock_print:
            exit_code = print_instance_list(dataset_name="demo", split="test", limit=10)

        self.assertEqual(exit_code, 0)
        mock_print.assert_called_once_with("demo__1\tdemo/repo\tFirst line")

    def test_read_manifest_loads_prepared_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            paths = build_paths("demo__1", tmpdir)
            (paths["work_dir"] / "manifest.json").write_text('{"official_env_image":"demo:image"}\n', encoding="utf-8")
            manifest = read_manifest(paths)

        self.assertEqual(manifest["official_env_image"], "demo:image")


if __name__ == "__main__":
    unittest.main()
