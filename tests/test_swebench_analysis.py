from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from swebench_harness.analyze_batch import analyze_batch_dir


class SwebenchAnalysisTest(unittest.TestCase):
    def test_analyze_batch_dir_combines_eval_and_session_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            batch_dir = Path(tmpdir) / "batch"
            batch_dir.mkdir(parents=True)
            run_id = "demo-run"
            instance_id = "demo__1"
            work_dir = batch_dir / instance_id
            work_dir.mkdir()
            prediction_path = work_dir / "prediction.json"
            prediction_path.write_text(
                json.dumps(
                    {
                        "instance_id": instance_id,
                        "model_name_or_path": "demo-model",
                        "model_patch": "diff --git a/src/app.py b/src/app.py\n",
                    }
                ),
                encoding="utf-8",
            )
            session_dir = Path(tmpdir) / "session-demo"
            session_dir.mkdir()
            (session_dir / "events.jsonl").write_text(
                "\n".join(
                    [
                        json.dumps({"type": "tty.input", "data": {"raw_text": 'escape "done"\r\n'}}),
                        json.dumps({"type": "session.ended", "data": {"exit_code": 0}}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            (batch_dir / "batch_manifest.json").write_text(json.dumps({"run_id": run_id}) + "\n", encoding="utf-8")
            (batch_dir / "results.jsonl").write_text(
                json.dumps(
                    {
                        "instance_id": instance_id,
                        "repo": "demo/repo",
                        "status": "completed",
                        "return_code": 0,
                        "work_dir": str(work_dir),
                        "prediction_file": str(prediction_path),
                        "session_id": "session-demo",
                        "session_dir": str(session_dir),
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            report_root = Path(tmpdir) / "eval"
            report_dir = report_root / run_id / "demo-model" / instance_id
            report_dir.mkdir(parents=True)
            (report_dir / "report.json").write_text(
                json.dumps(
                    {
                        instance_id: {
                            "resolved": True,
                            "tests_status": {
                                "FAIL_TO_PASS": {"success": ["test_demo"], "failure": []},
                                "PASS_TO_PASS": {"success": ["test_keep"], "failure": []},
                            },
                        }
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            with patch("swebench_harness.analyze_batch.RUN_EVALUATION_LOG_DIR", report_root):
                analysis = analyze_batch_dir(batch_dir)

        self.assertEqual(analysis["eval_outcome_counts"]["resolved"], 1)
        self.assertEqual(analysis["completion_mode_counts"]["escape"], 1)
        self.assertEqual(analysis["patch_type_counts"]["complete_fix"], 1)
        self.assertEqual(analysis["runs"][0]["report_file"], str(report_dir / "report.json"))

    def test_analyze_batch_dir_detects_escape_failure_then_exit(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            batch_dir = Path(tmpdir) / "batch"
            batch_dir.mkdir(parents=True)
            instance_id = "demo__2"
            work_dir = batch_dir / instance_id
            work_dir.mkdir()
            prediction_path = work_dir / "prediction.json"
            prediction_path.write_text(
                json.dumps(
                    {
                        "instance_id": instance_id,
                        "model_name_or_path": "demo-model",
                        "model_patch": "",
                    }
                ),
                encoding="utf-8",
            )
            session_dir = Path(tmpdir) / "session-demo"
            session_dir.mkdir()
            (session_dir / "events.jsonl").write_text(
                "\n".join(
                    [
                        json.dumps({"type": "tty.input", "data": {"raw_text": 'escape "done"\r\n'}}),
                        json.dumps({"type": "tty.output", "data": {"clean_text": "bash: escape: command not found\n"}}),
                        json.dumps({"type": "tty.input", "data": {"raw_text": "exit\r\n"}}),
                        json.dumps({"type": "session.ended", "data": {"exit_code": 127}}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            (batch_dir / "batch_manifest.json").write_text(json.dumps({"run_id": "demo-run"}) + "\n", encoding="utf-8")
            (batch_dir / "results.jsonl").write_text(
                json.dumps(
                    {
                        "instance_id": instance_id,
                        "repo": "demo/repo",
                        "status": "run_error",
                        "return_code": 127,
                        "work_dir": str(work_dir),
                        "prediction_file": str(prediction_path),
                        "session_id": "session-demo",
                        "session_dir": str(session_dir),
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            analysis = analyze_batch_dir(batch_dir)

        self.assertEqual(analysis["completion_mode_counts"]["escape_failed_then_exit"], 1)
        self.assertEqual(analysis["escape_failure_runs"], 1)
        self.assertEqual(analysis["shell_exit_runs"], 1)


if __name__ == "__main__":
    unittest.main()
