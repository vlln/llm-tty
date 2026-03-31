from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prepare one SWE-bench instance, run llm-tty, then hand the patch to the official SWE-bench harness.")
    parser.add_argument("--instance-id", required=True, help="SWE-bench instance id.")
    parser.add_argument("--work-dir", help="Working directory for prepared repo, exported patch, and predictions. Defaults to /tmp/<instance_id>.")
    parser.add_argument("--dataset-name", default="princeton-nlp/SWE-bench_Lite", help="Official dataset name.")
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


def build_paths(instance_id: str, work_dir: str | None) -> dict[str, Path]:
    base = Path(work_dir).resolve() if work_dir else Path("/tmp") / instance_id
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
        "swebench_harness/prepare_instance.py",
        "--instance-id",
        args.instance_id,
        "--dataset-name",
        args.dataset_name,
        "--output-dir",
        str(paths["work_dir"]),
    ]


def build_run_instance_command(args: argparse.Namespace, paths: dict[str, Path]) -> list[str]:
    command = [
        sys.executable,
        "swebench_harness/run_instance.py",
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
        "swebench_harness/official_eval.py",
        "--dataset-name",
        args.dataset_name,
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


def run_command(command: list[str]) -> int:
    return subprocess.run(command, check=False).returncode


def main() -> int:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    args = parse_args()
    paths = build_paths(args.instance_id, args.work_dir)

    for command in (
        build_prepare_command(args, paths),
        build_run_instance_command(args, paths),
        build_jsonl_command(paths),
    ):
        return_code = run_command(command)
        if return_code != 0:
            return return_code

    if args.skip_eval:
        return 0

    return run_command(build_official_eval_command(args, paths))


if __name__ == "__main__":
    raise SystemExit(main())
