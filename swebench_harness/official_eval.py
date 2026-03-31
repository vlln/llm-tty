from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path
import subprocess
import sys


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the official SWE-bench evaluation harness on exported predictions.")
    parser.add_argument("--dataset-name", default="princeton-nlp/SWE-bench_Lite", help="Official dataset name.")
    parser.add_argument("--predictions-path", required=True, help="Predictions JSON or JSONL path.")
    parser.add_argument("--instance-id", action="append", default=[], help="Optional instance id filter. Repeatable.")
    parser.add_argument("--run-id", required=True, help="Evaluation run id.")
    parser.add_argument("--max-workers", default="1", help="Value forwarded to the official harness.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if importlib.util.find_spec("swebench") is None:
        raise SystemExit("official SWE-bench package is not installed; install it before running official_eval.py")
    predictions_path = Path(args.predictions_path).resolve()
    command = [
        sys.executable,
        "-m",
        "swebench.harness.run_evaluation",
        "--dataset_name",
        args.dataset_name,
        "--predictions_path",
        str(predictions_path),
        "--max_workers",
        str(args.max_workers),
        "--run_id",
        args.run_id,
    ]
    for instance_id in args.instance_id:
        command.extend(["--instance_ids", instance_id])
    return subprocess.run(command, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
