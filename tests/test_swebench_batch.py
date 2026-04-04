from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from swebench_harness.run_batch import (
    InstanceSourceConfig,
    PromptBundleConfig,
    RunBatchConfig,
    RuntimeConfig,
    build_official_eval_command,
    build_paths,
    config_from_args,
    load_instances,
    parse_slice,
    resolved_run_config_payload,
    resolve_eval_dataset_name,
    snapshot_run_inputs,
    summarize,
    with_run_id,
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

    def test_resolve_eval_dataset_name_for_swe_bench(self) -> None:
        source = InstanceSourceConfig(type="swe_bench", subset="lite", split="dev")
        self.assertEqual(resolve_eval_dataset_name(source), "princeton-nlp/SWE-Bench_Lite")

    def test_build_official_eval_command_uses_batch_predictions(self) -> None:
        config = RunBatchConfig(
            instances=InstanceSourceConfig(type="swe_bench", subset="lite", split="dev"),
            run_id="batch-demo",
            num_workers=4,
            cache_level="instance",
            timeout="900",
            namespace="none",
            report_dir="/tmp/reports",
            clean="false",
            force_rebuild=True,
        )
        command = build_official_eval_command(config, Path("/tmp/predictions.jsonl"), ["demo__1", "demo__2"])
        self.assertIn("--predictions-path", command)
        self.assertIn("/tmp/predictions.jsonl", command)
        self.assertEqual(command.count("--instance-id"), 2)
        self.assertIn("--max-workers", command)
        self.assertIn("4", command)
        self.assertIn("--report-dir", command)
        self.assertIn("/tmp/reports", command)

    def test_build_official_eval_command_groups_instance_ids_for_official_wrapper(self) -> None:
        config = RunBatchConfig(
            instances=InstanceSourceConfig(type="swe_bench", subset="lite", split="dev"),
            run_id="batch-demo",
            num_workers=2,
            cache_level="instance",
        )
        command = build_official_eval_command(config, Path("/tmp/predictions.jsonl"), ["demo__1", "demo__2", "demo__3"])
        positions = [i for i, value in enumerate(command) if value == "--instance-id"]
        self.assertEqual(len(positions), 3)

    def test_build_official_eval_command_defaults_report_dir_under_batch(self) -> None:
        config = RunBatchConfig(
            instances=InstanceSourceConfig(type="swe_bench", subset="lite", split="dev"),
            run_id="batch-demo",
            num_workers=1,
            cache_level="instance",
        )
        predictions_path = Path("/tmp/batch/predictions.jsonl")
        command = build_official_eval_command(config, predictions_path, ["demo__1"])
        report_dir_index = command.index("--report-dir") + 1
        self.assertEqual(command[report_dir_index], "/tmp/batch/official_eval")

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

    def test_config_from_args_prefers_config_first_shape(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "batch.yaml"
            config_path.write_text(
                "\n".join(
                    [
                        "instances:",
                        "  type: swe_bench",
                        "  subset: lite",
                        "  split: test",
                        "  filter: '^pallets__flask-4045$'",
                        "prompts:",
                        "  system_file: swebench_harness/SYSTEM.md",
                        "runtime:",
                        "  launcher: swebench_harness/attach-swebench-instance.sh",
                        "num_workers: 2",
                    ]
                ),
                encoding="utf-8",
            )
            from argparse import Namespace

            config = config_from_args(
                Namespace(
                    config=[str(config_path)],
                    instances_type=None,
                    instances_subset=None,
                    instances_path_override=None,
                    instances_dataset_name=None,
                    instances_split=None,
                    instances_path=None,
                    instances_filter=None,
                    instances_slice=None,
                    instances_shuffle=False,
                    prompts_system_file=None,
                    prompts_compact_file=None,
                    runtime_launcher=None,
                    output_dir=None,
                    suffix="",
                    env_var_path=None,
                    model_name=None,
                    run_id=None,
                    num_workers=None,
                    random_delay_multiplier=None,
                    redo_existing=False,
                    namespace=None,
                    report_dir=None,
                    cache_level=None,
                    clean=None,
                    force_rebuild=False,
                    timeout=None,
                    skip_eval=False,
                    list_instances=False,
                )
            )
        self.assertEqual(config.instances.filter, "^pallets__flask-4045$")
        self.assertEqual(config.num_workers, 2)
        self.assertEqual(config.prompts.system_file, "swebench_harness/SYSTEM.md")
        self.assertEqual(config.runtime.launcher, "swebench_harness/attach-swebench-instance.sh")

    def test_with_run_id_preserves_instance_source_dataclass(self) -> None:
        config = RunBatchConfig(instances=InstanceSourceConfig(type="swe_bench", subset="lite", split="test"))
        updated = with_run_id(config, "demo-run")
        self.assertIsInstance(updated.instances, InstanceSourceConfig)
        self.assertEqual(updated.instances.type, "swe_bench")
        self.assertEqual(updated.run_id, "demo-run")

    def test_resolved_run_config_payload_uses_config_as_record(self) -> None:
        config = RunBatchConfig(
            instances=InstanceSourceConfig(type="swe_bench", subset="lite", split="test"),
            run_id="demo-run",
            num_workers=2,
        )
        payload = resolved_run_config_payload(config, selected_instance_ids=["demo__1", "demo__2"])
        self.assertEqual(payload["run_id"], "demo-run")
        self.assertEqual(payload["instances"]["type"], "swe_bench")
        self.assertEqual(payload["selected_instance_ids"], ["demo__1", "demo__2"])

    def test_snapshot_run_inputs_copies_prompt_and_launcher_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            system = tmp / "SYSTEM.md"
            compact = tmp / "COMPACT.md"
            launcher = tmp / "launcher.sh"
            system.write_text("system", encoding="utf-8")
            compact.write_text("compact", encoding="utf-8")
            launcher.write_text("#!/usr/bin/env bash\n", encoding="utf-8")

            config = RunBatchConfig(
                instances=InstanceSourceConfig(type="swe_bench", subset="lite", split="test"),
                prompts=PromptBundleConfig(system_file=str(system), compact_file=str(compact)),
                runtime=RuntimeConfig(launcher=str(launcher)),
            )
            snapped = snapshot_run_inputs(config, tmp / "batch")

            self.assertTrue(Path(snapped.prompts.system_file).exists())
            self.assertTrue(Path(snapped.prompts.compact_file).exists())
            self.assertTrue(Path(snapped.runtime.launcher).exists())
            self.assertEqual(Path(snapped.prompts.system_file).read_text(encoding="utf-8"), "system")
            self.assertEqual(Path(snapped.prompts.compact_file).read_text(encoding="utf-8"), "compact")


if __name__ == "__main__":
    unittest.main()
