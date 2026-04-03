from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the official SWE-bench evaluation harness on exported predictions.")
    parser.add_argument("--dataset-name", default="princeton-nlp/SWE-bench_Lite", help="Official dataset name.")
    parser.add_argument("--predictions-path", required=True, help="Predictions JSON or JSONL path.")
    parser.add_argument("--instance-id", action="append", default=[], help="Optional instance id filter. Repeatable.")
    parser.add_argument("--run-id", required=True, help="Evaluation run id.")
    parser.add_argument("--max-workers", default="1", help="Value forwarded to the official harness.")
    parser.add_argument("--split", default="test", help="Dataset split forwarded to the official harness.")
    parser.add_argument("--timeout", help="Optional per-instance timeout in seconds.")
    parser.add_argument("--namespace", help='Optional image namespace. Use "none" to disable remote namespace pulls.')
    parser.add_argument("--report-dir", help="Optional report directory forwarded to the official harness.")
    parser.add_argument("--cache-level", choices=("none", "base", "env", "instance"), help="Optional cache policy forwarded to the official harness.")
    parser.add_argument("--clean", choices=("true", "false"), help="Optional clean flag forwarded to the official harness.")
    parser.add_argument("--force-rebuild", choices=("true", "false"), help="Optional force rebuild flag forwarded to the official harness.")
    return parser.parse_args()


def build_command(args: argparse.Namespace) -> list[str]:
    predictions_path = Path(args.predictions_path).resolve()
    command = [
        sys.executable,
        "-m",
        "swebench.harness.run_evaluation",
        "--dataset_name",
        args.dataset_name,
        "--split",
        args.split,
        "--predictions_path",
        str(predictions_path),
        "--max_workers",
        str(args.max_workers),
        "--run_id",
        args.run_id,
    ]
    if args.timeout:
        command.extend(["--timeout", str(args.timeout)])
    if args.namespace:
        command.extend(["--namespace", str(args.namespace)])
    if args.report_dir:
        command.extend(["--report_dir", str(Path(args.report_dir).resolve())])
    if args.cache_level:
        command.extend(["--cache_level", args.cache_level])
    if args.clean:
        command.extend(["--clean", args.clean])
    if args.force_rebuild:
        command.extend(["--force_rebuild", args.force_rebuild])
    for instance_id in args.instance_id:
        command.extend(["--instance_ids", instance_id])
    return command


def load_prediction_records(path: Path) -> list[dict[str, object]]:
    if not path.exists():
        raise SystemExit(f"predictions file does not exist: {path}")
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    if path.suffix == ".json":
        payload = json.loads(text)
        if isinstance(payload, dict):
            return [value for value in payload.values() if isinstance(value, dict)]
        if isinstance(payload, list):
            return [value for value in payload if isinstance(value, dict)]
        raise SystemExit(f"unsupported predictions JSON payload: {path}")
    records: list[dict[str, object]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        if isinstance(payload, dict):
            records.append(payload)
    return records


def main() -> int:
    args = parse_args()
    if importlib.util.find_spec("swebench") is None:
        raise SystemExit("official SWE-bench package is not installed; install it before running official_eval.py")
    predictions_path = Path(args.predictions_path).resolve()
    predictions = load_prediction_records(predictions_path)
    if not predictions:
        print(f"No predictions found in {predictions_path}; skipping official SWE-bench eval.", file=sys.stderr)
        return 0
    command = build_command(args)
    return subprocess.run(command, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
