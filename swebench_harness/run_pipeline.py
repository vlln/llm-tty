from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from datetime import datetime
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from swebench_harness.instance_runtime import (
    ensure_instance_container,
    fetch_dataset_rows,
    fetch_instance,
    get_test_spec,
    remove_container,
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run one SWE-bench instance against an official instance container, then hand the patch to the official harness.")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--instance-id", help="SWE-bench instance id.")
    target.add_argument("--list-instances", action="store_true", help="List available instances for the selected dataset and exit.")
    parser.add_argument("--limit", type=int, help="Maximum number of instances printed by --list-instances. Defaults to all instances in an interactive terminal and 50 otherwise.")
    parser.add_argument("--work-dir", help="Working directory for task metadata, exported patch, and predictions. Defaults to a fresh directory under swebench_harness/runs/.")
    parser.add_argument("--dataset-name", default="princeton-nlp/SWE-bench_Lite", help="Official dataset name.")
    parser.add_argument("--split", default="test", help="Dataset split.")
    parser.add_argument("--model-name", help="Optional model_name_or_path override written into predictions.")
    parser.add_argument("--run-id", help="Official SWE-bench evaluation run id. Defaults to llm-tty-<instance_id>.")
    parser.add_argument("--max-workers", default="1", help="Value forwarded to the official harness.")
    parser.add_argument("--timeout", help="Optional per-instance timeout in seconds for the official harness.")
    parser.add_argument("--eval-mode", choices=("auto", "remote", "local-build"), default="auto", help="Accepted for compatibility with existing experiment tooling. The new agent runtime always uses the official local instance image path.")
    parser.add_argument("--cache-level", choices=("none", "base", "env", "instance"), help="Official harness cache level.")
    parser.add_argument("--clean", choices=("true", "false"), help="Optional clean flag forwarded to the official harness.")
    parser.add_argument("--force-rebuild", choices=("true", "false"), help="Optional force rebuild flag forwarded to the official harness.")
    parser.add_argument("--official-arg", action="append", default=[], help="Extra raw argument token forwarded to official_eval.py. Repeat as needed.")
    parser.add_argument("--skip-eval", action="store_true", help="Only run the agent and export the patch; do not invoke the official harness.")
    return parser.parse_args()


def load_dotenv(dotenv_path: Path) -> None:
    if not dotenv_path.exists():
        return
    for line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def write_list_output(lines: list[str]) -> None:
    text = "\n".join(lines)
    if text:
        text += "\n"
    if not sys.stdout.isatty():
        sys.stdout.write(text)
        return

    pager = os.environ.get("PAGER", "less -FRX")
    try:
        subprocess.run(shlex.split(pager), input=text, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        sys.stdout.write(text)


def resolve_list_limit(limit: int | None) -> int:
    if limit is not None:
        return limit
    return sys.maxsize if sys.stdout.isatty() else 50


def print_instance_list(*, dataset_name: str, split: str, limit: int) -> int:
    lines: list[str] = []
    for count, row in enumerate(fetch_dataset_rows(dataset_name=dataset_name, split=split)):
        if count >= limit:
            break
        record = row.get("row", {})
        if not isinstance(record, dict):
            continue
        title = str(record.get("problem_statement", "")).splitlines()[0]
        lines.append(f"{record['instance_id']}\t{record['repo']}\t{title}")
    write_list_output(lines)
    return 0


def default_work_dir(instance_id: str) -> Path:
    runs_dir = PROJECT_ROOT / "swebench_harness" / "runs"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base_name = f"{instance_id}-{stamp}"
    candidate = runs_dir / base_name
    suffix = 2
    while candidate.exists():
        candidate = runs_dir / f"{base_name}-{suffix}"
        suffix += 1
    return candidate


def build_paths(instance_id: str, work_dir: str | None) -> dict[str, Path]:
    base = Path(work_dir).resolve() if work_dir else default_work_dir(instance_id)
    return {
        "work_dir": base,
        "problem_statement": base / "problem_statement.txt",
        "patch": base / "model.patch",
        "prediction": base / "prediction.json",
        "predictions_jsonl": base / "predictions.jsonl",
        "manifest": base / "manifest.json",
        "logs": base / "logs",
    }


def build_run_instance_command(args: argparse.Namespace, paths: dict[str, Path], container_name: str) -> list[str]:
    command = [
        sys.executable,
        str(PROJECT_ROOT / "swebench_harness" / "run_instance.py"),
        "--container-name",
        container_name,
        "--problem-statement-file",
        str(paths["problem_statement"]),
        "--patch-output",
        str(paths["patch"]),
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
        f"import json, pathlib; record = json.loads(pathlib.Path({str(paths['prediction'])!r}).read_text('utf-8')); "
        f"pathlib.Path({str(paths['predictions_jsonl'])!r}).write_text(json.dumps(record, ensure_ascii=False) + '\\n', 'utf-8')",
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
    if args.cache_level:
        command.extend(["--cache-level", args.cache_level])
    if args.clean:
        command.extend(["--clean", args.clean])
    if args.force_rebuild:
        command.extend(["--force-rebuild", args.force_rebuild])
    command.extend(args.official_arg)
    return command


def write_manifest(
    *,
    paths: dict[str, Path],
    instance: dict[str, object],
    image_keys: dict[str, str],
    container_name: str,
    dataset_name: str,
    split: str,
) -> None:
    spec = get_test_spec(instance=instance)
    payload = {
        "instance_id": str(instance["instance_id"]),
        "repo": str(instance["repo"]),
        "base_commit": str(instance["base_commit"]),
        "problem_statement_file": str(paths["problem_statement"]),
        "dataset_name": dataset_name,
        "split": split,
        "official_base_image": image_keys["base_image"],
        "official_env_image": image_keys["env_image"],
        "official_instance_image": image_keys["instance_image"],
        "instance_container_name": container_name,
        "container_workdir": "/testbed",
        "install_repo_script": spec.install_repo_script,
    }
    paths["manifest"].parent.mkdir(parents=True, exist_ok=True)
    paths["manifest"].write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def has_empty_model_patch(paths: dict[str, Path]) -> bool:
    patch_path = paths["patch"]
    if patch_path.exists():
        return patch_path.read_text(encoding="utf-8").strip() == ""

    prediction_path = paths["prediction"]
    if not prediction_path.exists():
        return False
    try:
        record = json.loads(prediction_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    return str(record.get("model_patch", "")).strip() == ""


def main() -> int:
    args = parse_args()
    load_dotenv(PROJECT_ROOT / ".env")

    if args.list_instances:
        return print_instance_list(
            dataset_name=args.dataset_name,
            split=args.split,
            limit=resolve_list_limit(args.limit),
        )

    paths = build_paths(args.instance_id, args.work_dir)
    paths["work_dir"].mkdir(parents=True, exist_ok=True)
    paths["logs"].mkdir(parents=True, exist_ok=True)

    instance = fetch_instance(dataset_name=args.dataset_name, split=args.split, instance_id=args.instance_id)
    paths["problem_statement"].write_text(str(instance["problem_statement"]).rstrip() + "\n", encoding="utf-8")

    container_name = ""
    try:
        container_name, image_keys = ensure_instance_container(
            instance=instance,
            run_id=args.run_id or f"llm-tty-{args.instance_id}",
            log_dir=paths["logs"],
        )
        write_manifest(
            paths=paths,
            instance=instance,
            image_keys=image_keys,
            container_name=container_name,
            dataset_name=args.dataset_name,
            split=args.split,
        )

        run_instance_command = build_run_instance_command(args, paths, container_name)
        if subprocess.run(run_instance_command, check=False).returncode != 0:
            return 1

        if has_empty_model_patch(paths):
            return 3

        if subprocess.run(build_jsonl_command(paths), check=False).returncode != 0:
            return 1

        if args.skip_eval:
            return 0

        return subprocess.run(build_official_eval_command(args, paths), check=False).returncode
    finally:
        if container_name:
            remove_container(container_name)


if __name__ == "__main__":
    raise SystemExit(main())
