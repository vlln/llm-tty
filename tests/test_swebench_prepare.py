from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from urllib.error import HTTPError

from swebench_harness.prepare_instance import (
    clone_repo,
    dataset_cache_path,
    fetch_dataset_rows,
    fetch_instance,
    normalize_namespace,
    repo_cache_dir,
    resolve_official_env_image,
    resolve_official_image_keys,
    write_agent_inputs,
)


class SwebenchPrepareTest(unittest.TestCase):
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

    def test_fetch_instance_scans_paginated_rows(self) -> None:
        pages = [
            {"rows": [{"row": {"instance_id": f"demo__{index}"}} for index in range(100)]},
            {"rows": [{"row": {"instance_id": "target__3", "repo": "demo/repo"}}]},
        ]

        with patch("swebench_harness.prepare_instance.load_cached_dataset_rows", return_value=None), patch(
            "swebench_harness.prepare_instance.write_dataset_rows_cache"
        ), patch("swebench_harness.prepare_instance.fetch_json", side_effect=pages) as mock_fetch:
            record = fetch_instance(
                dataset_name="princeton-nlp/SWE-bench_Lite",
                split="test",
                instance_id="target__3",
            )

        self.assertEqual(record["instance_id"], "target__3")
        self.assertEqual(mock_fetch.call_count, 2)
        self.assertIn("offset=0", mock_fetch.call_args_list[0].args[0])
        self.assertIn("offset=100", mock_fetch.call_args_list[1].args[0])

    def test_fetch_dataset_rows_prefers_local_cache(self) -> None:
        cached_rows = [{"row": {"instance_id": "cached__1", "repo": "demo/repo"}}]

        with patch("swebench_harness.prepare_instance.load_cached_dataset_rows", return_value=cached_rows), patch(
            "swebench_harness.prepare_instance.fetch_json"
        ) as mock_fetch:
            rows = fetch_dataset_rows(dataset_name="princeton-nlp/SWE-bench_Lite", split="test")

        self.assertEqual(rows, cached_rows)
        mock_fetch.assert_not_called()

    def test_fetch_dataset_rows_falls_back_to_cache_after_http_error(self) -> None:
        cached_rows = [{"row": {"instance_id": "cached__1", "repo": "demo/repo"}}]
        http_error = HTTPError("https://example.com", 502, "Bad Gateway", hdrs=None, fp=None)

        with patch("swebench_harness.prepare_instance.load_cached_dataset_rows", return_value=cached_rows), patch(
            "swebench_harness.prepare_instance.fetch_json", side_effect=http_error
        ):
            rows = fetch_dataset_rows(dataset_name="princeton-nlp/SWE-bench_Lite", split="test", prefer_cache=False)

        self.assertEqual(rows, cached_rows)

    def test_dataset_cache_path_normalizes_dataset_and_split(self) -> None:
        path = dataset_cache_path(dataset_name="princeton-nlp/SWE-bench_Lite", split="test")

        self.assertTrue(str(path).endswith("swebench_harness/cache/datasets/princeton-nlp__SWE-bench_Lite__test.json"))

    def test_repo_cache_dir_normalizes_repo_name(self) -> None:
        cache_dir = repo_cache_dir("psf/requests")
        self.assertTrue(str(cache_dir).endswith("swebench_harness/cache/repos/psf__requests.git"))

    def test_clone_repo_uses_local_cache_when_provided(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_dir = Path(tmpdir) / "repo"
            cache_dir = Path(tmpdir) / "cache.git"
            with patch("swebench_harness.prepare_instance.ensure_repo_cache") as ensure_cache, patch(
                "swebench_harness.prepare_instance.subprocess.run"
            ) as run:
                clone_repo(repo="psf/requests", base_commit="abc123", repo_dir=repo_dir, cache_dir=cache_dir)

        ensure_cache.assert_called_once_with(repo="psf/requests", cache_dir=cache_dir)
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(
            commands[0],
            [
                "git",
                "clone",
                "--no-checkout",
                "--reference-if-able",
                str(cache_dir),
                "--dissociate",
                "https://github.com/psf/requests.git",
                str(repo_dir),
            ],
        )
        self.assertEqual(commands[1], ["git", "-C", str(repo_dir), "checkout", "-q", "abc123"])

    def test_normalize_namespace_treats_none_string_as_disabled(self) -> None:
        self.assertIsNone(normalize_namespace("none"))
        self.assertIsNone(normalize_namespace(""))
        self.assertEqual(normalize_namespace("swebench"), "swebench")

    def test_resolve_official_env_image_requires_official_swebench_package(self) -> None:
        instance = {"instance_id": "demo__1"}
        with patch("swebench_harness.prepare_instance.importlib.import_module", side_effect=ImportError):
            with self.assertRaisesRegex(RuntimeError, "official `swebench` package"):
                resolve_official_env_image(instance=instance, namespace=None)

    def test_resolve_official_env_image_reads_env_key_from_official_helper(self) -> None:
        instance = {"instance_id": "demo__1"}

        class Spec:
            env_image_key = "sweb.env.x86_64.demo:latest"
            instance_image_key = "sweb.eval.x86_64.demo__1:latest"

        module = type("DockerBuildModule", (), {"get_test_specs_from_dataset": staticmethod(lambda dataset, namespace=None: [Spec()])})()
        with patch("swebench_harness.prepare_instance.importlib.import_module", return_value=module):
            image = resolve_official_env_image(instance=instance, namespace="none")

        self.assertEqual(image, "sweb.env.x86_64.demo:latest")

    def test_resolve_official_image_keys_reads_both_env_and_instance_keys(self) -> None:
        instance = {"instance_id": "demo__1"}

        class Spec:
            env_image_key = "sweb.env.x86_64.demo:latest"
            instance_image_key = "sweb.eval.x86_64.demo__1:latest"

        module = type("DockerBuildModule", (), {"get_test_specs_from_dataset": staticmethod(lambda dataset, namespace=None: [Spec()])})()
        with patch("swebench_harness.prepare_instance.importlib.import_module", return_value=module):
            keys = resolve_official_image_keys(instance=instance, namespace="none")

        self.assertEqual(
            keys,
            {
                "env_image": "sweb.env.x86_64.demo:latest",
                "instance_image": "sweb.eval.x86_64.demo__1:latest",
            },
        )


if __name__ == "__main__":
    unittest.main()
