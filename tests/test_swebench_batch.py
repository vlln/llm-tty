from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from swebench_harness.run_manifest import load_manifest, main as run_manifest_main


class SwebenchBatchTest(unittest.TestCase):
    def test_load_manifest_reads_jsonl_objects(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            manifest = Path(tmpdir) / "manifest.jsonl"
            manifest.write_text(
                json.dumps({"instance_id": "demo__1", "repo": "/tmp/repo", "problem_statement_file": "/tmp/problem.txt"}) + "\n",
                encoding="utf-8",
            )

            entries = load_manifest(manifest)

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["instance_id"], "demo__1")

    def test_run_manifest_writes_patch_status_and_predictions(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            repo = tmp / "repo"
            repo.mkdir()
            problem = tmp / "problem.txt"
            problem.write_text("Fix the bug.", encoding="utf-8")
            manifest = tmp / "manifest.jsonl"
            output_dir = tmp / "out"
            predictions = tmp / "predictions.jsonl"
            manifest.write_text(
                json.dumps(
                    {
                        "instance_id": "demo__1",
                        "repo": str(repo),
                        "problem_statement_file": str(problem),
                        "model_name": "demo-model",
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            with (
                patch("swebench_harness.run_manifest.run_llm_tty", return_value=0),
                patch("swebench_harness.run_manifest.git_diff", return_value="diff --git a/a b/a\n"),
                patch(
                    "sys.argv",
                    [
                        "run_manifest.py",
                        "--manifest",
                        str(manifest),
                        "--output-dir",
                        str(output_dir),
                        "--predictions-jsonl",
                        str(predictions),
                        "--image",
                        "python:3.10-slim",
                    ],
                ),
            ):
                exit_code = run_manifest_main()

            self.assertEqual(exit_code, 0)
            self.assertEqual((output_dir / "demo__1.patch").read_text(encoding="utf-8"), "diff --git a/a b/a\n")
            status = json.loads((output_dir / "demo__1.status.json").read_text(encoding="utf-8"))
            self.assertEqual(status["exit_code"], 0)
            prediction_lines = (predictions).read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(prediction_lines), 1)
            self.assertEqual(json.loads(prediction_lines[0])["model_name_or_path"], "demo-model")


if __name__ == "__main__":
    unittest.main()
