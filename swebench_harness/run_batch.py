from __future__ import annotations

import argparse
import json
import os
import random
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from swebench_harness.batch_worker import run_batch_instance
from swebench_harness.instance_runtime import ensure_instance_container, fetch_dataset_rows, get_test_spec, remove_container


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Batch-first SWE-bench runner: generate predictions with llm-tty, then hand the whole batch to official SWE-bench eval."
    )
    parser.add_argument("--dataset-name", default="princeton-nlp/SWE-bench_Lite", help="Official dataset name.")
    parser.add_argument("--split", default="test", help="Dataset split.")
    parser.add_argument("--instance-id", action="append", default=[], help="Select one or more explicit instance ids.")
    parser.add_argument("--instances-file", help="Optional file listing one instance id per line.")
    parser.add_argument("--filter", default=".*", help="Regex filter applied to instance ids after source loading.")
    parser.add_argument("--slice", default="", help="Python-style slice expression applied after filtering.")
    parser.add_argument("--shuffle", action="store_true", help="Shuffle selected instances before execution.")
    parser.add_argument("--seed", type=int, default=0, help="Seed used when shuffling.")
    parser.add_argument("--output-dir", help="Batch output directory. Defaults to swebench_harness/batches/<timestamp>.")
    parser.add_argument("--model-name", help="Optional model_name_or_path override written into predictions.")
    parser.add_argument("--run-id", help="Run id shared by the batch and forwarded to official eval.")
    parser.add_argument("--num-workers", type=int, default=1, help="Concurrent llm-tty workers. Mirrors SWE-agent batch style.")
    parser.add_argument("--random-delay-multiplier", type=float, default=0.0, help="Random startup delay in seconds before each worker starts.")
    parser.add_argument("--namespace", help='Optional image namespace. Use "none" to disable remote namespace pulls.')
    parser.add_argument("--report-dir", help="Optional report directory forwarded to official eval.")
    parser.add_argument("--cache-level", choices=("none", "base", "env", "instance"), default="instance", help="Official eval cache policy.")
    parser.add_argument("--clean", choices=("true", "false"), help="Optional clean flag forwarded to official eval.")
    parser.add_argument("--force-rebuild", action="store_true", help="Force rebuild official instance images before execution.")
    parser.add_argument("--timeout", help="Optional per-instance timeout in seconds for official eval.")
    parser.add_argument("--skip-eval", action="store_true", help="Only generate predictions; do not run official eval.")
    parser.add_argument("--list-instances", action="store_true", help="Print selected instances and exit.")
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
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def default_output_dir() -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return PROJECT_ROOT / "swebench_harness" / "batches" / stamp


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_slice(spec: str) -> slice:
    if not spec:
        return slice(None)
    parts = spec.split(":")
    if len(parts) > 3:
        raise SystemExit(f"invalid slice expression: {spec}")

    def convert(value: str) -> int | None:
        return None if value == "" else int(value)

    values = [convert(part) for part in parts]
    while len(values) < 3:
        values.append(None)
    return slice(values[0], values[1], values[2])


def load_selected_ids(args: argparse.Namespace) -> set[str]:
    selected = set(args.instance_id)
    if args.instances_file:
        path = Path(args.instances_file).resolve()
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                selected.add(stripped)
    return selected


def select_instances(args: argparse.Namespace) -> list[dict[str, Any]]:
    rows = fetch_dataset_rows(dataset_name=args.dataset_name, split=args.split)
    explicit_ids = load_selected_ids(args)
    pattern = re.compile(args.filter)
    selected = [
        row
        for row in rows
        if (not explicit_ids or str(row["instance_id"]) in explicit_ids) and pattern.search(str(row["instance_id"]))
    ]
    selected = selected[parse_slice(args.slice)]
    if args.shuffle:
        rng = random.Random(args.seed)
        rng.shuffle(selected)
    return selected


def build_paths(output_dir: Path, instance_id: str) -> dict[str, Path]:
    work_dir = output_dir / "runs" / instance_id
    return {
        "work_dir": work_dir,
        "logs": work_dir / "logs",
        "problem_statement": work_dir / "problem_statement.txt",
        "patch": work_dir / "model.patch",
        "prediction": work_dir / "prediction.json",
        "manifest": work_dir / "manifest.json",
    }


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records), encoding="utf-8")


def write_instance_manifest(
    *,
    path: Path,
    instance: dict[str, Any],
    image_keys: dict[str, str],
    container_name: str,
    namespace: str | None,
) -> None:
    spec = get_test_spec(instance=instance, namespace=namespace)
    write_json(
        path,
        {
            "instance_id": str(instance["instance_id"]),
            "repo": str(instance["repo"]),
            "base_commit": str(instance["base_commit"]),
            "official_base_image": image_keys["base_image"],
            "official_env_image": image_keys["env_image"],
            "official_instance_image": image_keys["instance_image"],
            "instance_container_name": container_name,
            "container_workdir": "/testbed",
            "install_repo_script": image_keys["install_repo_script"],
            "instance_image_key": spec.instance_image_key,
            "env_image_key": spec.env_image_key,
        },
    )


def classify_status(*, return_code: int, patch: str | None) -> str:
    if return_code != 0:
        return "run_error"
    if patch is None or patch.strip() == "":
        return "empty_patch"
    return "completed"


def run_one_instance(
    *,
    instance: dict[str, Any],
    output_dir: Path,
    run_id: str,
    model_name: str | None,
    namespace: str | None,
    force_rebuild: bool,
    random_delay_multiplier: float,
) -> dict[str, Any]:
    instance_id = str(instance["instance_id"])
    paths = build_paths(output_dir, instance_id)
    paths["work_dir"].mkdir(parents=True, exist_ok=True)
    paths["logs"].mkdir(parents=True, exist_ok=True)
    paths["problem_statement"].write_text(str(instance["problem_statement"]).rstrip() + "\n", encoding="utf-8")

    if random_delay_multiplier > 0:
        time.sleep(random.random() * random_delay_multiplier)

    container_name = ""
    started_at = utc_now_iso()
    try:
        container_name, image_keys = ensure_instance_container(
            instance=instance,
            run_id=run_id,
            log_dir=paths["logs"],
            namespace=namespace,
            force_rebuild=force_rebuild,
        )
        write_instance_manifest(
            path=paths["manifest"],
            instance=instance,
            image_keys=image_keys,
            container_name=container_name,
            namespace=namespace,
        )
        return_code = run_batch_instance(
            llm_tty_root=PROJECT_ROOT,
            container_name=container_name,
            instance_id=instance_id,
            model_name=model_name or os.environ.get("LLM_MODEL", "llm-tty"),
            problem_statement=str(instance["problem_statement"]),
            patch_output=paths["patch"],
            prediction_output=paths["prediction"],
        )
        patch = paths["patch"].read_text(encoding="utf-8") if paths["patch"].exists() else None
        record = {
            "instance_id": instance_id,
            "repo": str(instance["repo"]),
            "status": classify_status(return_code=return_code, patch=patch),
            "return_code": return_code,
            "started_at": started_at,
            "finished_at": utc_now_iso(),
            "work_dir": str(paths["work_dir"]),
            "prediction_file": str(paths["prediction"]),
            "patch_file": str(paths["patch"]),
            "patch_empty": patch is None or patch.strip() == "",
        }
        return record
    finally:
        if container_name:
            remove_container(container_name)


def build_official_eval_command(args: argparse.Namespace, predictions_path: Path, instance_ids: list[str]) -> list[str]:
    command = [
        sys.executable,
        str(PROJECT_ROOT / "swebench_harness" / "official_eval.py"),
        "--dataset-name",
        args.dataset_name,
        "--split",
        args.split,
        "--predictions-path",
        str(predictions_path),
        "--run-id",
        args.run_id,
        "--max-workers",
        str(args.num_workers),
        "--cache-level",
        args.cache_level,
    ]
    if args.timeout:
        command.extend(["--timeout", str(args.timeout)])
    if args.namespace:
        command.extend(["--namespace", str(args.namespace)])
    if args.report_dir:
        command.extend(["--report-dir", str(Path(args.report_dir).resolve())])
    if args.clean:
        command.extend(["--clean", args.clean])
    if args.force_rebuild:
        command.extend(["--force-rebuild", "true"])
    for instance_id in instance_ids:
        command.extend(["--instance-id", instance_id])
    return command


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    status_counts: dict[str, int] = {}
    by_repo: dict[str, int] = {}
    for record in records:
        status = str(record["status"])
        repo = str(record["repo"])
        status_counts[status] = status_counts.get(status, 0) + 1
        by_repo[repo] = by_repo.get(repo, 0) + 1
    return {
        "total_instances": len(records),
        "status_counts": dict(sorted(status_counts.items())),
        "repo_counts": dict(sorted(by_repo.items())),
    }


def main() -> int:
    args = parse_args()
    if args.num_workers < 1:
        raise SystemExit("--num-workers must be >= 1")
    if args.random_delay_multiplier < 0:
        raise SystemExit("--random-delay-multiplier must be >= 0")

    load_dotenv(PROJECT_ROOT / ".env")
    namespace = None if args.namespace == "none" else args.namespace
    selected = select_instances(args)
    if not selected:
        raise SystemExit("no SWE-bench instances selected")

    if args.list_instances:
        for row in selected:
            print(f"{row['instance_id']}\t{row['repo']}\t{str(row.get('problem_statement', '')).splitlines()[0]}")
        return 0

    output_dir = Path(args.output_dir).resolve() if args.output_dir else default_output_dir()
    output_dir.mkdir(parents=True, exist_ok=True)
    run_id = args.run_id or f"llm-tty-batch-{output_dir.name}"
    args.run_id = run_id

    write_json(
        output_dir / "batch_manifest.json",
        {
            "created_at": utc_now_iso(),
            "dataset_name": args.dataset_name,
            "split": args.split,
            "run_id": run_id,
            "instance_ids": [str(row["instance_id"]) for row in selected],
            "filter": args.filter,
            "slice": args.slice,
            "shuffle": args.shuffle,
            "seed": args.seed,
            "num_workers": args.num_workers,
            "random_delay_multiplier": args.random_delay_multiplier,
            "cache_level": args.cache_level,
            "skip_eval": args.skip_eval,
        },
    )

    records: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=args.num_workers) as executor:
        futures = [
            executor.submit(
                run_one_instance,
                instance=row,
                output_dir=output_dir,
                run_id=run_id,
                model_name=args.model_name,
                namespace=namespace,
                force_rebuild=args.force_rebuild,
                random_delay_multiplier=args.random_delay_multiplier,
            )
            for row in selected
        ]
        for future in as_completed(futures):
            record = future.result()
            records.append(record)
            print(
                f"[run_batch] {record['instance_id']} status={record['status']} return_code={record['return_code']}",
                file=sys.stderr,
            )

    records.sort(key=lambda item: str(item["instance_id"]))
    write_jsonl(output_dir / "results.jsonl", records)

    prediction_records: list[dict[str, Any]] = []
    for record in records:
        prediction_path = Path(str(record["prediction_file"]))
        if prediction_path.exists():
            prediction_records.append(json.loads(prediction_path.read_text(encoding="utf-8")))
    predictions_path = output_dir / "predictions.jsonl"
    write_jsonl(predictions_path, prediction_records)

    summary = summarize(records)
    eval_return_code = None
    if not args.skip_eval:
        eval_return_code = subprocess.run(
            build_official_eval_command(args, predictions_path, [str(row["instance_id"]) for row in selected]),
            check=False,
        ).returncode
        summary["eval_return_code"] = eval_return_code

    write_json(output_dir / "summary.json", summary)
    return int(eval_return_code or 0)


if __name__ == "__main__":
    raise SystemExit(main())
