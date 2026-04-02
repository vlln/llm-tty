from __future__ import annotations

import argparse
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from swebench_harness.run_pipeline import (
    build_official_eval_command,
    build_paths,
    build_prepare_command,
    build_run_instance_command,
    default_work_dir,
    docker_is_available,
    docker_image_exists,
    ensure_official_env_image,
    iter_instances,
    load_dotenv,
    read_manifest,
    resolve_eval_mode,
    resolve_list_limit,
    print_instance_list,
    has_empty_model_patch,
    main as run_pipeline_main,
    write_list_output,
)


class SwebenchPipelineTest(unittest.TestCase):
    def test_has_empty_model_patch_true_for_empty_patch_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            paths = build_paths("demo__1", tmpdir)
            paths["patch"].write_text("", encoding="utf-8")
            self.assertTrue(has_empty_model_patch(paths))

    def test_has_empty_model_patch_false_for_non_empty_patch_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            paths = build_paths("demo__1", tmpdir)
            paths["patch"].write_text("diff --git a/a b/a\n", encoding="utf-8")
            self.assertFalse(has_empty_model_patch(paths))

    def test_build_paths_defaults_to_unique_run_dir(self) -> None:
        fixed_now = datetime(2026, 3, 31, 12, 34, 56)
        with patch("swebench_harness.run_pipeline.datetime") as mock_datetime:
            mock_datetime.now.return_value = fixed_now
            mock_datetime.strftime = datetime.strftime
            paths = build_paths("demo__1", None)

        expected = Path("/home/vlln/Project/llm-tty/swebench_harness/runs/demo__1-20260331-123456")
        self.assertEqual(paths["work_dir"], expected)
        self.assertEqual(paths["prediction"], expected / "prediction.json")

    def test_default_work_dir_avoids_existing_directory_collision(self) -> None:
        fixed_now = datetime(2026, 3, 31, 12, 34, 56)
        existing = Path("/home/vlln/Project/llm-tty/swebench_harness/runs/demo__1-20260331-123456")
        with patch("swebench_harness.run_pipeline.datetime") as mock_datetime, patch.object(Path, "exists", autospec=True) as mock_exists:
            mock_datetime.now.return_value = fixed_now
            mock_datetime.strftime = datetime.strftime
            mock_exists.side_effect = lambda path: path == existing
            work_dir = default_work_dir("demo__1")

        self.assertEqual(work_dir, Path("/home/vlln/Project/llm-tty/swebench_harness/runs/demo__1-20260331-123456-2"))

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
        self.assertNotIn("--namespace", prepare)
        self.assertIn("--predictions-output", run_instance)
        self.assertIn(str(paths["prediction"]), run_instance)
        self.assertIn("sweb.env.x86_64.demo:latest", run_instance)
        self.assertIn("--namespace", official)
        self.assertIn("none", official)
        self.assertIn("--report-dir", official)
        self.assertIn("/tmp/reports", official)
        self.assertIn("--split", official)
        self.assertIn("test", official)

    def test_build_commands_keep_agent_prepare_decoupled_from_eval_mode(self) -> None:
        args = argparse.Namespace(
            instance_id="demo__1",
            work_dir="/tmp/demo",
            dataset_name="princeton-nlp/SWE-bench_Lite",
            split="test",
            limit=50,
            model_name="demo-model",
            run_id="demo-run",
            max_workers="1",
            timeout=None,
            eval_mode="auto",
            official_arg=[],
            skip_eval=False,
        )
        paths = build_paths(args.instance_id, args.work_dir)

        with (
            patch("swebench_harness.run_pipeline.docker_is_available", return_value=True),
            patch("swebench_harness.run_pipeline.fetch_instance", return_value={"instance_id": "demo__1"}),
            patch(
                "swebench_harness.run_pipeline.resolve_official_image_keys",
                side_effect=[
                    {"env_image": "sweb.env.x86_64.demo:latest", "instance_image": "sweb.eval.x86_64.demo__1:latest"},
                    {"env_image": "swebench/sweb.env.x86_64.demo:latest", "instance_image": "swebench/sweb.eval.x86_64.demo_1776_1:latest"},
                ],
            ),
            patch("swebench_harness.run_pipeline.docker_image_exists", return_value=False),
        ):
            prepare = build_prepare_command(args, paths)
            official = build_official_eval_command(args, paths)

        self.assertNotIn("--namespace", prepare)
        self.assertIn("--namespace", official)
        self.assertIn("none", official)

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
                    "--eval-mode",
                    "remote",
                    "--skip-eval",
                ],
            ), patch("swebench_harness.run_pipeline.subprocess.run") as mock_run, patch(
                "swebench_harness.run_pipeline.ensure_official_env_image"
            ) as mock_ensure:
                mock_run.return_value.returncode = 0
                exit_code = run_pipeline_main()

        self.assertEqual(exit_code, 0)
        self.assertEqual(mock_run.call_count, 3)
        mock_ensure.assert_called_once_with(
            dataset_name="princeton-nlp/SWE-bench_Lite",
            split="test",
            instance_id="demo__1",
            image_key="sweb.env.x86_64.demo:latest",
        )
        run_instance_command = mock_run.call_args_list[1].args[0]
        self.assertIn("sweb.env.x86_64.demo:latest", run_instance_command)

    def test_main_stops_before_official_eval_when_model_patch_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            manifest_path = Path(tmpdir) / "manifest.json"
            manifest_path.write_text('{"official_env_image":"sweb.env.x86_64.demo:latest"}\n', encoding="utf-8")
            patch_path = Path(tmpdir) / "model.patch"
            patch_path.write_text("", encoding="utf-8")
            prediction_path = Path(tmpdir) / "prediction.json"
            prediction_path.write_text(
                '{"instance_id":"demo__1","model_name_or_path":"demo","model_patch":""}\n',
                encoding="utf-8",
            )
            with patch(
                "sys.argv",
                [
                    "run_pipeline.py",
                    "--instance-id",
                    "demo__1",
                    "--work-dir",
                    tmpdir,
                    "--eval-mode",
                    "remote",
                ],
            ), patch("swebench_harness.run_pipeline.subprocess.run") as mock_run, patch(
                "swebench_harness.run_pipeline.ensure_official_env_image"
            ):
                mock_run.return_value.returncode = 0
                exit_code = run_pipeline_main()

        self.assertEqual(exit_code, 3)
        self.assertEqual(mock_run.call_count, 3)

    def test_load_dotenv_does_not_override_existing_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            dotenv = Path(tmpdir) / ".env"
            dotenv.write_text("export TEST_KEEP=from_file\nexport TEST_NEW=from_file\n", encoding="utf-8")
            with patch.dict(os.environ, {"TEST_KEEP": "existing"}, clear=False):
                load_dotenv(dotenv)
                self.assertEqual(os.environ["TEST_KEEP"], "existing")
                self.assertEqual(os.environ["TEST_NEW"], "from_file")

    def test_print_instance_list_uses_first_problem_line(self) -> None:
        with (
            patch(
                "swebench_harness.run_pipeline.fetch_dataset_rows",
                return_value=[
                    {
                        "row": {
                            "instance_id": "demo__1",
                            "repo": "demo/repo",
                            "problem_statement": "First line\nSecond line",
                        }
                    }
                ],
            ),
            patch("swebench_harness.run_pipeline.write_list_output") as mock_write,
        ):
            exit_code = print_instance_list(dataset_name="demo", split="test", limit=10)

        self.assertEqual(exit_code, 0)
        mock_write.assert_called_once_with(["demo__1\tdemo/repo\tFirst line"])

    def test_iter_instances_reads_shared_dataset_cache_layer(self) -> None:
        with patch(
            "swebench_harness.run_pipeline.fetch_dataset_rows",
            return_value=[{"row": {"instance_id": "demo__1"}}, {"row": {"instance_id": "demo__2"}}],
        ) as mock_fetch:
            records = list(iter_instances(dataset_name="demo", split="test"))

        self.assertEqual(records, [{"instance_id": "demo__1"}, {"instance_id": "demo__2"}])
        mock_fetch.assert_called_once_with(dataset_name="demo", split="test")

    def test_write_list_output_uses_stdout_when_not_a_tty(self) -> None:
        with patch("sys.stdout.isatty", return_value=False), patch("sys.stdout.write") as mock_write:
            write_list_output(["a", "b"])

        mock_write.assert_called_once_with("a\nb\n")

    def test_write_list_output_uses_pager_when_stdout_is_a_tty(self) -> None:
        with (
            patch("sys.stdout.isatty", return_value=True),
            patch.dict(os.environ, {"PAGER": "less -FRX"}, clear=False),
            patch("swebench_harness.run_pipeline.subprocess.run") as mock_run,
        ):
            write_list_output(["a", "b"])

        mock_run.assert_called_once_with(["less", "-FRX"], input="a\nb\n", text=True, check=True)

    def test_resolve_list_limit_defaults_to_all_instances_for_tty(self) -> None:
        with patch("sys.stdout.isatty", return_value=True):
            limit = resolve_list_limit(None)

        self.assertEqual(limit, os.sys.maxsize)

    def test_resolve_list_limit_defaults_to_50_for_non_tty(self) -> None:
        with patch("sys.stdout.isatty", return_value=False):
            limit = resolve_list_limit(None)

        self.assertEqual(limit, 50)

    def test_resolve_list_limit_keeps_explicit_value(self) -> None:
        self.assertEqual(resolve_list_limit(123), 123)

    def test_docker_is_available_returns_false_when_command_is_missing(self) -> None:
        with patch("swebench_harness.run_pipeline.subprocess.run", side_effect=OSError):
            self.assertFalse(docker_is_available())

    def test_docker_image_exists_returns_false_when_command_is_missing(self) -> None:
        with patch("swebench_harness.run_pipeline.subprocess.run", side_effect=OSError):
            self.assertFalse(docker_image_exists("demo:image"))

    def test_ensure_official_env_image_skips_build_when_image_exists(self) -> None:
        with (
            patch("swebench_harness.run_pipeline.docker_image_exists", return_value=True),
            patch("swebench_harness.run_pipeline.fetch_instance") as mock_fetch,
        ):
            ensure_official_env_image(
                dataset_name="demo",
                split="test",
                instance_id="demo__1",
                image_key="demo:image",
            )

        mock_fetch.assert_not_called()

    def test_ensure_official_env_image_builds_missing_image_via_official_helper(self) -> None:
        class MockClient:
            def close(self) -> None:
                return None

        mock_client = MockClient()
        mock_docker = type("DockerModule", (), {"from_env": staticmethod(lambda: mock_client)})

        class MockDockerBuild:
            @staticmethod
            def build_env_images(client, dataset, max_workers, instance_image_tag, env_image_tag):
                self.assertIs(client, mock_client)
                self.assertEqual(dataset, [{"instance_id": "demo__1"}])
                self.assertEqual(max_workers, 1)
                self.assertEqual(instance_image_tag, "latest")
                self.assertEqual(env_image_tag, "latest")
                return (["demo:image"], [])

        with (
            patch("swebench_harness.run_pipeline.docker_image_exists", side_effect=[False, True]),
            patch("swebench_harness.run_pipeline.fetch_instance", return_value={"instance_id": "demo__1"}) as mock_fetch,
            patch(
                "swebench_harness.run_pipeline.importlib.import_module",
                side_effect=[mock_docker, MockDockerBuild],
            ),
        ):
            ensure_official_env_image(
                dataset_name="demo",
                split="test",
                instance_id="demo__1",
                image_key="demo:image",
            )

        mock_fetch.assert_called_once_with(dataset_name="demo", split="test", instance_id="demo__1")

    def test_resolve_eval_mode_prefers_local_cached_image_when_available(self) -> None:
        with (
            patch("swebench_harness.run_pipeline.docker_is_available", return_value=True),
            patch("swebench_harness.run_pipeline.fetch_instance", return_value={"instance_id": "demo__1"}),
            patch(
                "swebench_harness.run_pipeline.resolve_official_image_keys",
                return_value={"env_image": "sweb.env.x86_64.demo:latest", "instance_image": "sweb.eval.x86_64.demo__1:latest"},
            ),
            patch("swebench_harness.run_pipeline.docker_image_exists", side_effect=[True]),
        ):
            self.assertEqual(resolve_eval_mode("auto", dataset_name="demo", split="test", instance_id="demo__1"), "local-build")

    def test_resolve_eval_mode_prefers_remote_cached_image_when_local_one_is_absent(self) -> None:
        with (
            patch("swebench_harness.run_pipeline.docker_is_available", return_value=True),
            patch("swebench_harness.run_pipeline.fetch_instance", return_value={"instance_id": "demo__1"}),
            patch(
                "swebench_harness.run_pipeline.resolve_official_image_keys",
                side_effect=[
                    {"env_image": "sweb.env.x86_64.demo:latest", "instance_image": "sweb.eval.x86_64.demo__1:latest"},
                    {"env_image": "swebench/sweb.env.x86_64.demo:latest", "instance_image": "swebench/sweb.eval.x86_64.demo_1776_1:latest"},
                ],
            ),
            patch("swebench_harness.run_pipeline.docker_image_exists", side_effect=[False, False, True]),
        ):
            self.assertEqual(resolve_eval_mode("auto", dataset_name="demo", split="test", instance_id="demo__1"), "remote")

    def test_resolve_eval_mode_falls_back_to_remote_when_docker_is_unavailable(self) -> None:
        with patch("swebench_harness.run_pipeline.docker_is_available", return_value=False):
            self.assertEqual(resolve_eval_mode("auto", dataset_name="demo", split="test", instance_id="demo__1"), "remote")

    def test_resolve_eval_mode_falls_back_to_local_build_when_no_cached_image_matches(self) -> None:
        with (
            patch("swebench_harness.run_pipeline.docker_is_available", return_value=True),
            patch("swebench_harness.run_pipeline.fetch_instance", return_value={"instance_id": "demo__1"}),
            patch(
                "swebench_harness.run_pipeline.resolve_official_image_keys",
                side_effect=[
                    {"env_image": "sweb.env.x86_64.demo:latest", "instance_image": "sweb.eval.x86_64.demo__1:latest"},
                    {"env_image": "swebench/sweb.env.x86_64.demo:latest", "instance_image": "swebench/sweb.eval.x86_64.demo_1776_1:latest"},
                ],
            ),
            patch("swebench_harness.run_pipeline.docker_image_exists", side_effect=[False, False, False, False]),
        ):
            self.assertEqual(resolve_eval_mode("auto", dataset_name="demo", split="test", instance_id="demo__1"), "local-build")

    def test_resolve_eval_mode_keeps_explicit_choice(self) -> None:
        self.assertEqual(resolve_eval_mode("remote"), "remote")
        self.assertEqual(resolve_eval_mode("local-build"), "local-build")

    def test_read_manifest_loads_prepared_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            paths = build_paths("demo__1", tmpdir)
            (paths["work_dir"] / "manifest.json").write_text('{"official_env_image":"demo:image"}\n', encoding="utf-8")
            manifest = read_manifest(paths)

        self.assertEqual(manifest["official_env_image"], "demo:image")


if __name__ == "__main__":
    unittest.main()
