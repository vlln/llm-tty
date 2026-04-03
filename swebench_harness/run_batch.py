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
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from swebench_harness.batch_worker import run_batch_instance
from swebench_harness.instance_runtime import ensure_instance_container, get_test_spec, remove_container


PROJECT_ROOT = Path(__file__).resolve().parent.parent

SWE_BENCH_DATASET_MAPPING = {
    "full": "princeton-nlp/SWE-Bench",
    "verified": "princeton-nlp/SWE-Bench_Verified",
    "lite": "princeton-nlp/SWE-Bench_Lite",
    "multimodal": "princeton-nlp/SWE-Bench_Multimodal",
    "multilingual": "swe-bench/SWE-Bench_Multilingual",
}


@dataclass(frozen=True)
class InstanceSourceConfig:
    type: Literal["swe_bench", "huggingface", "file"]
    subset: str = "lite"
    path_override: str | None = None
    dataset_name: str | None = None
    split: str = "dev"
    path: str | None = None
    filter: str = ".*"
    slice: str = ""
    shuffle: bool = False

    @property
    def id(self) -> str:
        if self.type == "swe_bench":
            return f"swe_bench_{self.subset}_{self.split}"
        if self.type == "huggingface":
            dataset_name = self.dataset_name or "unknown"
            dataset_name = "".join(ch for ch in dataset_name if ch.isalnum() or ch in "-_")
            return f"{dataset_name}_{self.split}"
        path = Path(self.path or "instances")
        return path.stem


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Batch-first SWE-bench runner aligned to SWE-agent-style instance sourcing and official SWE-bench evaluation."
    )
    parser.add_argument("--instances-type", choices=("swe_bench", "huggingface", "file"), default="swe_bench")
    parser.add_argument("--instances-subset", choices=tuple(SWE_BENCH_DATASET_MAPPING.keys()), default="lite")
    parser.add_argument("--instances-path-override", help="Override the dataset path used for --instances-type swe_bench.")
    parser.add_argument("--instances-dataset-name", help="Dataset name for --instances-type huggingface.")
    parser.add_argument("--instances-split", default="dev", help="Split for the chosen instance source.")
    parser.add_argument("--instances-path", help="Path for --instances-type file.")
    parser.add_argument("--instances-filter", default=".*", help="Regex applied to instance ids.")
    parser.add_argument("--instances-slice", default="", help="Python-style slice applied after filtering.")
    parser.add_argument("--instances-shuffle", action="store_true", help="Shuffle instances before filtering and slicing.")
    parser.add_argument("--instance-id", action="append", default=[], help="Additional explicit instance ids to include after source loading.")
    parser.add_argument("--output-dir", help="Batch output directory. Defaults to swebench_harness/batches/<timestamp>.")
    parser.add_argument("--suffix", default="", help="Optional suffix appended to the default output directory name.")
    parser.add_argument("--env-var-path", help="Optional .env path, aligned with SWE-agent's env_var_path concept.")
    parser.add_argument("--model-name", help="Optional model_name_or_path override written into predictions.")
    parser.add_argument("--run-id", help="Run id shared by the batch and forwarded to official eval.")
    parser.add_argument("--num-workers", type=int, default=1)
    parser.add_argument("--random-delay-multiplier", type=float, default=0.3)
    parser.add_argument("--redo-existing", action="store_true", help="Do not skip existing completed prediction artifacts.")
    parser.add_argument("--namespace", help='Optional image namespace. Use "none" to disable remote namespace pulls.')
    parser.add_argument("--report-dir", help="Optional report directory forwarded to official eval.")
    parser.add_argument("--cache-level", choices=("none", "base", "env", "instance"), default="instance")
    parser.add_argument("--clean", choices=("true", "false"), help="Optional clean flag forwarded to official eval.")
    parser.add_argument("--force-rebuild", action="store_true")
    parser.add_argument("--timeout", help="Optional per-instance timeout in seconds for official eval.")
    parser.add_argument("--skip-eval", action="store_true", help="Only generate predictions; do not run official eval.")
    parser.add_argument("--list-instances", action="store_true", help="Print selected instances and exit.")
    return parser.parse_args()


def load_dotenv(dotenv_path: Path | None) -> None:
    if dotenv_path is None or not dotenv_path.exists():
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


def default_output_dir(source: InstanceSourceConfig, suffix: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    suffix_part = f"__{suffix}" if suffix else ""
    return PROJECT_ROOT / "swebench_harness" / "batches" / f"{source.id}__{stamp}{suffix_part}"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_slice(spec: str) -> slice:
    if spec == "":
        return slice(None)
    parts = spec.split(":")
    if len(parts) > 3:
        raise SystemExit(f"invalid slice expression: {spec}")
    values = [None if part == "" else int(part) for part in parts]
    while len(values) < 3:
        values.append(None)
    return slice(values[0], values[1], values[2])


def source_config_from_args(args: argparse.Namespace) -> InstanceSourceConfig:
    return InstanceSourceConfig(
        type=getattr(args, "instances_type"),
        subset=getattr(args, "instances_subset", "lite"),
        path_override=getattr(args, "instances_path_override", None),
        dataset_name=getattr(args, "instances_dataset_name", None),
        split=getattr(args, "instances_split", "dev"),
        path=getattr(args, "instances_path", None),
        filter=getattr(args, "instances_filter", ".*"),
        slice=getattr(args, "instances_slice", ""),
        shuffle=getattr(args, "instances_shuffle", False),
    )


def load_dataset_rows(dataset_name: str, split: str) -> list[dict[str, Any]]:
    from datasets import load_dataset

    return [dict(row) for row in load_dataset(dataset_name, split=split)]  # type: ignore[arg-type]


def _filter_rows(rows: list[dict[str, Any]], *, filter_: str, slice_: str, shuffle: bool) -> list[dict[str, Any]]:
    if shuffle:
        rows = sorted(rows.copy(), key=lambda row: str(row["instance_id"]))
        random.seed(42)
        random.shuffle(rows)
    pattern = re.compile(filter_)
    rows = [row for row in rows if pattern.match(str(row["instance_id"]))]
    return rows[parse_slice(slice_)]


def _load_rows_from_file(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise SystemExit(f"instance file must contain a JSON list: {path}")
    rows: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            raise SystemExit(f"instance file contains non-object entry: {path}")
        rows.append(item)
    return rows


def load_instances(source: InstanceSourceConfig) -> list[dict[str, Any]]:
    if source.type == "swe_bench":
        dataset_name = source.path_override or SWE_BENCH_DATASET_MAPPING[source.subset]
        rows = load_dataset_rows(dataset_name, source.split)
        return _filter_rows(rows, filter_=source.filter, slice_=source.slice, shuffle=source.shuffle)

    if source.type == "huggingface":
        if not source.dataset_name:
            raise SystemExit("--instances-dataset-name is required for --instances-type huggingface")
        rows = load_dataset_rows(source.dataset_name, source.split)
        return _filter_rows(rows, filter_=source.filter, slice_=source.slice, shuffle=source.shuffle)

    if not source.path:
        raise SystemExit("--instances-path is required for --instances-type file")
    rows = _load_rows_from_file(Path(source.path).resolve())
    return _filter_rows(rows, filter_=source.filter, slice_=source.slice, shuffle=source.shuffle)


def apply_explicit_instance_ids(rows: list[dict[str, Any]], explicit_ids: list[str]) -> list[dict[str, Any]]:
    if not explicit_ids:
        return rows
    explicit = set(explicit_ids)
    return [row for row in rows if str(row["instance_id"]) in explicit]


def build_paths(output_dir: Path, instance_id: str) -> dict[str, Path]:
    work_dir = output_dir / instance_id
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


def should_skip_instance(*, prediction_path: Path, redo_existing: bool) -> bool:
    return (not redo_existing) and prediction_path.exists()


def run_instance(
    *,
    instance: dict[str, Any],
    output_dir: Path,
    run_id: str,
    model_name: str | None,
    namespace: str | None,
    force_rebuild: bool,
    random_delay_multiplier: float,
    redo_existing: bool,
) -> dict[str, Any]:
    instance_id = str(instance["instance_id"])
    paths = build_paths(output_dir, instance_id)
    paths["work_dir"].mkdir(parents=True, exist_ok=True)
    paths["logs"].mkdir(parents=True, exist_ok=True)
    paths["problem_statement"].write_text(str(instance["problem_statement"]).rstrip() + "\n", encoding="utf-8")

    if should_skip_instance(prediction_path=paths["prediction"], redo_existing=redo_existing):
        return {
            "instance_id": instance_id,
            "repo": str(instance.get("repo", "")),
            "status": "skipped",
            "return_code": 0,
            "started_at": utc_now_iso(),
            "finished_at": utc_now_iso(),
            "work_dir": str(paths["work_dir"]),
            "prediction_file": str(paths["prediction"]),
            "patch_file": str(paths["patch"]),
            "patch_empty": False,
        }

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
        return {
            "instance_id": instance_id,
            "repo": str(instance.get("repo", "")),
            "status": classify_status(return_code=return_code, patch=patch),
            "return_code": return_code,
            "started_at": started_at,
            "finished_at": utc_now_iso(),
            "work_dir": str(paths["work_dir"]),
            "prediction_file": str(paths["prediction"]),
            "patch_file": str(paths["patch"]),
            "patch_empty": patch is None or patch.strip() == "",
        }
    finally:
        if container_name:
            remove_container(container_name)


def build_official_eval_command(args: argparse.Namespace, predictions_path: Path, instance_ids: list[str]) -> list[str]:
    command = [
        sys.executable,
        str(PROJECT_ROOT / "swebench_harness" / "official_eval.py"),
        "--dataset-name",
        resolve_eval_dataset_name(source_config_from_args(args)),
        "--split",
        args.instances_split,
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


def resolve_eval_dataset_name(source: InstanceSourceConfig) -> str:
    if source.type == "swe_bench":
        return source.path_override or SWE_BENCH_DATASET_MAPPING[source.subset]
    if source.type == "huggingface":
        assert source.dataset_name is not None
        return source.dataset_name
    raise SystemExit("official SWE-bench batch eval only supports dataset-backed instance sources")


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    status_counts: dict[str, int] = {}
    repo_counts: dict[str, int] = {}
    for record in records:
        status = str(record["status"])
        repo = str(record.get("repo", ""))
        status_counts[status] = status_counts.get(status, 0) + 1
        repo_counts[repo] = repo_counts.get(repo, 0) + 1
    return {
        "total_instances": len(records),
        "status_counts": dict(sorted(status_counts.items())),
        "repo_counts": dict(sorted(repo_counts.items())),
    }


def main() -> int:
    args = parse_args()
    if args.num_workers < 1:
        raise SystemExit("--num-workers must be >= 1")
    if args.random_delay_multiplier < 0:
        raise SystemExit("--random-delay-multiplier must be >= 0")

    env_var_path = Path(args.env_var_path).resolve() if args.env_var_path else PROJECT_ROOT / ".env"
    load_dotenv(env_var_path)

    source = source_config_from_args(args)
    namespace = None if args.namespace == "none" else args.namespace
    selected = apply_explicit_instance_ids(load_instances(source), args.instance_id)
    if not selected:
        raise SystemExit("no instances selected")

    if args.list_instances:
        for row in selected:
            title = str(row.get("problem_statement", "")).splitlines()[0]
            print(f"{row['instance_id']}\t{row.get('repo', '')}\t{title}")
        return 0

    output_dir = Path(args.output_dir).resolve() if args.output_dir else default_output_dir(source, args.suffix)
    output_dir.mkdir(parents=True, exist_ok=True)
    run_id = args.run_id or f"llm-tty-batch-{output_dir.name}"
    args.run_id = run_id

    write_json(
        output_dir / "batch_manifest.json",
        {
            "created_at": utc_now_iso(),
            "run_id": run_id,
            "instance_source": {
                "type": source.type,
                "subset": source.subset,
                "path_override": source.path_override,
                "dataset_name": source.dataset_name,
                "split": source.split,
                "path": source.path,
                "filter": source.filter,
                "slice": source.slice,
                "shuffle": source.shuffle,
            },
            "instance_ids": [str(row["instance_id"]) for row in selected],
            "num_workers": args.num_workers,
            "random_delay_multiplier": args.random_delay_multiplier,
            "redo_existing": args.redo_existing,
            "cache_level": args.cache_level,
            "skip_eval": args.skip_eval,
        },
    )

    records: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=min(args.num_workers, len(selected))) as executor:
        futures = [
            executor.submit(
                run_instance,
                instance=row,
                output_dir=output_dir,
                run_id=run_id,
                model_name=args.model_name,
                namespace=namespace,
                force_rebuild=args.force_rebuild,
                random_delay_multiplier=args.random_delay_multiplier * max(0, args.num_workers - 1),
                redo_existing=args.redo_existing,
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

    predictions: list[dict[str, Any]] = []
    eval_instance_ids: list[str] = []
    for record in records:
        prediction_path = Path(str(record["prediction_file"]))
        if prediction_path.exists():
            predictions.append(json.loads(prediction_path.read_text(encoding="utf-8")))
            if record["status"] != "skipped":
                eval_instance_ids.append(str(record["instance_id"]))
    predictions_path = output_dir / "predictions.jsonl"
    write_jsonl(predictions_path, predictions)

    summary = summarize(records)
    if not args.skip_eval and source.type in {"swe_bench", "huggingface"}:
        summary["eval_return_code"] = subprocess.run(
            build_official_eval_command(args, predictions_path, eval_instance_ids),
            check=False,
        ).returncode
    elif not args.skip_eval:
        summary["eval_skipped_reason"] = "official eval only supports dataset-backed instance sources"

    write_json(output_dir / "summary.json", summary)
    return int(summary.get("eval_return_code", 0))


if __name__ == "__main__":
    raise SystemExit(main())
