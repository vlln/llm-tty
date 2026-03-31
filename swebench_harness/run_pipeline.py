from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from swebench_harness.prepare_instance import DATASET_SERVER, ROWS_PAGE_SIZE, fetch_json


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prepare one SWE-bench instance, run llm-tty, then hand the patch to the official SWE-bench harness.")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--instance-id", help="SWE-bench instance id.")
    target.add_argument("--list-instances", action="store_true", help="List available instances for the selected dataset and exit.")
    parser.add_argument("--limit", type=int, default=50, help="Maximum number of instances printed by --list-instances.")
    parser.add_argument("--work-dir", help="Working directory for prepared repo, exported patch, and predictions. Defaults to swebench_harness/runs/<instance_id>.")
    parser.add_argument("--dataset-name", default="princeton-nlp/SWE-bench_Lite", help="Official dataset name.")
    parser.add_argument("--split", default="test", help="Dataset split.")
    parser.add_argument("--image", default="python:3.10-slim", help="Docker image used as the agent runtime environment.")
    parser.add_argument("--model-name", help="Optional model_name_or_path override written into predictions.")
    parser.add_argument("--run-id", help="Official SWE-bench evaluation run id. Defaults to llm-tty-<instance_id>.")
    parser.add_argument("--max-workers", default="1", help="Value forwarded to the official harness.")
    parser.add_argument("--timeout", help="Optional per-instance timeout in seconds for the official harness.")
    parser.add_argument("--eval-mode", choices=("remote", "local-build"), default="remote", help='Official eval mode. "local-build" maps to "--namespace none".')
    parser.add_argument("--official-arg", action="append", default=[], help="Extra raw argument token forwarded to official_eval.py. Repeat as needed.")
    parser.add_argument("--skip-eval", action="store_true", help="Only prepare the instance and run the agent; do not invoke the official harness.")
    return parser.parse_args()


def load_dotenv(dotenv_path: Path) -> None:
    if not dotenv_path.exists():
        return
    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key or key in os.environ:
            continue
        os.environ[key] = value


def iter_instances(*, dataset_name: str, split: str):
    offset = 0
    while True:
        query = (
            f"dataset={dataset_name}&config=default&split={split}&offset={offset}&length={ROWS_PAGE_SIZE}"
        )
        data = fetch_json(f"{DATASET_SERVER}/rows?{query}")
        rows = data.get("rows", [])
        if not isinstance(rows, list) or not rows:
            return
        for row in rows:
            record = row.get("row", {})
            if isinstance(record, dict):
                yield record
        if len(rows) < ROWS_PAGE_SIZE:
            return
        offset += ROWS_PAGE_SIZE


def print_instance_list(*, dataset_name: str, split: str, limit: int) -> int:
    count = 0
    for record in iter_instances(dataset_name=dataset_name, split=split):
        title = str(record.get("problem_statement", "")).splitlines()[0]
        print(f"{record['instance_id']}\t{record['repo']}\t{title}")
        count += 1
        if count >= limit:
            break
    return 0


def build_paths(instance_id: str, work_dir: str | None) -> dict[str, Path]:
    base = Path(work_dir).resolve() if work_dir else PROJECT_ROOT / "swebench_harness" / "runs" / instance_id
    return {
        "work_dir": base,
        "repo": base / "repo",
        "problem_statement": base / "problem_statement.txt",
        "patch": base / "model.patch",
        "prediction": base / "prediction.json",
        "predictions_jsonl": base / "predictions.jsonl",
    }


def build_prepare_command(args: argparse.Namespace, paths: dict[str, Path]) -> list[str]:
    return [
        sys.executable,
        str(PROJECT_ROOT / "swebench_harness" / "prepare_instance.py"),
        "--instance-id",
        args.instance_id,
        "--dataset-name",
        args.dataset_name,
        "--split",
        args.split,
        "--output-dir",
        str(paths["work_dir"]),
    ]


def build_run_instance_command(args: argparse.Namespace, paths: dict[str, Path]) -> list[str]:
    command = [
        sys.executable,
        str(PROJECT_ROOT / "swebench_harness" / "run_instance.py"),
        "--repo",
        str(paths["repo"]),
        "--problem-statement-file",
        str(paths["problem_statement"]),
        "--patch-output",
        str(paths["patch"]),
        "--image",
        args.image,
        "--instance-id",
        args.instance_id,
        "--predictions-output",
        str(paths["prediction"]),
    ]
    if args.model_name:
        command.extend(["--model-name", args.model_name])
    return command


def build_jsonl_command(paths: dict[str, Path]) -> list[str]:
    return [
        sys.executable,
        "-c",
        (
            "import json, pathlib; "
            f"record = json.loads(pathlib.Path({str(paths['prediction'])!r}).read_text(encoding='utf-8')); "
            f"path = pathlib.Path({str(paths['predictions_jsonl'])!r}); "
            "path.write_text(json.dumps(record, ensure_ascii=False) + '\\n', encoding='utf-8')"
        ),
    ]


def build_official_eval_command(args: argparse.Namespace, paths: dict[str, Path]) -> list[str]:
    command = [
        sys.executable,
        str(PROJECT_ROOT / "swebench_harness" / "official_eval.py"),
        "--dataset-name",
        args.dataset_name,
        "--split",
        args.split,
        "--predictions-path",
        str(paths["predictions_jsonl"]),
        "--run-id",
        args.run_id or f"llm-tty-{args.instance_id}",
        "--instance-id",
        args.instance_id,
        "--max-workers",
        str(args.max_workers),
    ]
    if args.timeout:
        command.extend(["--timeout", str(args.timeout)])
    if args.eval_mode == "local-build":
        command.extend(["--namespace", "none"])
    command.extend(args.official_arg)
    return command


def run_command(command: list[str], *, cwd: Path | None = None) -> int:
    return subprocess.run(command, check=False, cwd=cwd).returncode


def main() -> int:
    load_dotenv(PROJECT_ROOT / ".env")
    args = parse_args()
    if args.list_instances:
        return print_instance_list(dataset_name=args.dataset_name, split=args.split, limit=args.limit)

    paths = build_paths(args.instance_id, args.work_dir)
    paths["work_dir"].mkdir(parents=True, exist_ok=True)

    for command in (
        build_prepare_command(args, paths),
        build_run_instance_command(args, paths),
        build_jsonl_command(paths),
    ):
        return_code = run_command(command, cwd=PROJECT_ROOT)
        if return_code != 0:
            return return_code

    if args.skip_eval:
        return 0

    return run_command(build_official_eval_command(args, paths), cwd=paths["work_dir"])


if __name__ == "__main__":
    raise SystemExit(main())
