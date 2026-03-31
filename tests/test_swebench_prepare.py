from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from swebench_harness.prepare_instance import clone_repo, dataset_alias, fetch_instance, repo_cache_dir, write_agent_inputs


class SwebenchPrepareTest(unittest.TestCase):
    def test_dataset_alias_normalizes_name(self) -> None:
        self.assertEqual(dataset_alias("princeton-nlp/SWE-bench_Lite"), "SWE_bench_Lite")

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

        with patch("swebench_harness.prepare_instance.fetch_json", side_effect=pages) as mock_fetch:
            record = fetch_instance(
                dataset_name="princeton-nlp/SWE-bench_Lite",
                split="test",
                instance_id="target__3",
            )

        self.assertEqual(record["instance_id"], "target__3")
        self.assertEqual(mock_fetch.call_count, 2)
        self.assertIn("offset=0", mock_fetch.call_args_list[0].args[0])
        self.assertIn("offset=100", mock_fetch.call_args_list[1].args[0])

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
        self.assertEqual(commands[0], ["git", "clone", "--shared", "--no-checkout", str(cache_dir), str(repo_dir)])
        self.assertEqual(commands[1], ["git", "-C", str(repo_dir), "remote", "set-url", "origin", "https://github.com/psf/requests.git"])
        self.assertEqual(commands[2], ["git", "-C", str(repo_dir), "checkout", "-q", "abc123"])


if __name__ == "__main__":
    unittest.main()
