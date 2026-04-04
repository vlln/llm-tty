from __future__ import annotations

import argparse
import copy
import json
import os
import random
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from swebench_harness.analyze_batch import analyze_batch_dir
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


@dataclass(frozen=True)
class PromptBundleConfig:
    system_file: str = "swebench_harness/SYSTEM.md"
    compact_file: str = "swebench_harness/COMPACT.md"


@dataclass(frozen=True)
class RuntimeConfig:
    launcher: str = "swebench_harness/attach-swebench-instance.sh"


@dataclass(frozen=True)
class RunBatchConfig:
    instances: InstanceSourceConfig
    prompts: PromptBundleConfig = PromptBundleConfig()
    runtime: RuntimeConfig = RuntimeConfig()
    output_dir: str = "DEFAULT"
    suffix: str = ""
    env_var_path: str | None = None
    model_name: str | None = None
    run_id: str | None = None
    num_workers: int = 1
    random_delay_multiplier: float = 0.3
    redo_existing: bool = False
    namespace: str | None = None
    report_dir: str | None = None
    cache_level: Literal["none", "base", "env", "instance"] = "instance"
    clean: Literal["true", "false"] | None = None
    force_rebuild: bool = False
    timeout: str | None = None
    skip_eval: bool = False
    list_instances: bool = False


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Batch-first SWE-bench runner aligned to SWE-agent-style instance sourcing and official SWE-bench evaluation."
    )
    parser.add_argument("--config", action="append", default=[], help="Load batch config from YAML or JSON. Repeatable.")
    parser.add_argument("--instances.type", dest="instances_type", choices=("swe_bench", "huggingface", "file"))
    parser.add_argument("--instances.subset", dest="instances_subset", choices=tuple(SWE_BENCH_DATASET_MAPPING.keys()))
    parser.add_argument("--instances.path_override", dest="instances_path_override")
    parser.add_argument("--instances.dataset_name", dest="instances_dataset_name")
    parser.add_argument("--instances.split", dest="instances_split")
    parser.add_argument("--instances.path", dest="instances_path")
    parser.add_argument("--instances.filter", dest="instances_filter")
    parser.add_argument("--instances.slice", dest="instances_slice")
    parser.add_argument("--instances.shuffle", dest="instances_shuffle", action="store_true")
    parser.add_argument("--prompts.system_file", dest="prompts_system_file")
    parser.add_argument("--prompts.compact_file", dest="prompts_compact_file")
    parser.add_argument("--runtime.launcher", dest="runtime_launcher")
    parser.add_argument("--output_dir", help="Batch output directory. Defaults to swebench_harness/batches/<timestamp>.")
    parser.add_argument("--suffix", default="", help="Optional suffix appended to the default output directory name.")
    parser.add_argument("--env_var_path", help="Optional .env path, aligned with SWE-agent's env_var_path concept.")
    parser.add_argument("--model_name", help="Optional model_name_or_path override written into predictions.")
    parser.add_argument("--run_id", help="Run id shared by the batch and forwarded to official eval.")
    parser.add_argument("--num_workers", type=int)
    parser.add_argument("--random_delay_multiplier", type=float)
    parser.add_argument("--redo_existing", action="store_true", help="Do not skip existing completed prediction artifacts.")
    parser.add_argument("--namespace", help='Optional image namespace. Use "none" to disable remote namespace pulls.')
    parser.add_argument("--report_dir", help="Optional report directory forwarded to official eval.")
    parser.add_argument("--cache_level", choices=("none", "base", "env", "instance"))
    parser.add_argument("--clean", choices=("true", "false"), help="Optional clean flag forwarded to official eval.")
    parser.add_argument("--force_rebuild", action="store_true")
    parser.add_argument("--timeout", help="Optional per-instance timeout in seconds for official eval.")
    parser.add_argument("--skip_eval", action="store_true", help="Only generate predictions; do not run official eval.")
    parser.add_argument("--list_instances", action="store_true", help="Print selected instances and exit.")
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


def _deep_update(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_update(base[key], value)
        else:
            base[key] = value
    return base


def _load_config_file(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        payload = json.loads(text)
    else:
        import yaml

        payload = yaml.safe_load(text)
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise SystemExit(f"config file must contain a mapping: {path}")
    return payload


def config_from_args(args: argparse.Namespace) -> RunBatchConfig:
    merged: dict[str, Any] = {
        "instances": {"type": "swe_bench", "subset": "lite", "split": "dev", "filter": ".*", "slice": "", "shuffle": False},
        "prompts": {"system_file": "swebench_harness/SYSTEM.md", "compact_file": "swebench_harness/COMPACT.md"},
        "runtime": {"launcher": "swebench_harness/attach-swebench-instance.sh"},
        "output_dir": "DEFAULT",
        "suffix": "",
        "env_var_path": None,
        "model_name": None,
        "run_id": None,
        "num_workers": 1,
        "random_delay_multiplier": 0.3,
        "redo_existing": False,
        "namespace": None,
        "report_dir": None,
        "cache_level": "instance",
        "clean": None,
        "force_rebuild": False,
        "timeout": None,
        "skip_eval": False,
        "list_instances": False,
    }
    for config_path in args.config:
        _deep_update(merged, _load_config_file(Path(config_path).resolve()))

    cli_override = {
        "instances": {
            key: value
            for key, value in {
                "type": args.instances_type,
                "subset": args.instances_subset,
                "path_override": args.instances_path_override,
                "dataset_name": args.instances_dataset_name,
                "split": args.instances_split,
                "path": args.instances_path,
                "filter": args.instances_filter,
                "slice": args.instances_slice,
                "shuffle": True if args.instances_shuffle else None,
            }.items()
            if value is not None
        },
        "prompts": {
            key: value
            for key, value in {
                "system_file": args.prompts_system_file,
                "compact_file": args.prompts_compact_file,
            }.items()
            if value is not None
        },
        "runtime": {
            key: value
            for key, value in {
                "launcher": args.runtime_launcher,
            }.items()
            if value is not None
        },
        "output_dir": args.output_dir,
        "suffix": args.suffix if args.suffix != "" else None,
        "env_var_path": args.env_var_path,
        "model_name": args.model_name,
        "run_id": args.run_id,
        "num_workers": args.num_workers,
        "random_delay_multiplier": args.random_delay_multiplier,
        "redo_existing": True if args.redo_existing else None,
        "namespace": args.namespace,
        "report_dir": args.report_dir,
        "cache_level": args.cache_level,
        "clean": args.clean,
        "force_rebuild": True if args.force_rebuild else None,
        "timeout": args.timeout,
        "skip_eval": True if args.skip_eval else None,
        "list_instances": True if args.list_instances else None,
    }
    _deep_update(
        merged,
        {
            key: value
            for key, value in cli_override.items()
            if value is not None and value != {}
        },
    )
    return RunBatchConfig(
        instances=InstanceSourceConfig(**merged["instances"]),
        prompts=PromptBundleConfig(**merged["prompts"]),
        runtime=RuntimeConfig(**merged["runtime"]),
        **{k: v for k, v in merged.items() if k not in {"instances", "prompts", "runtime"}},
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
            raise SystemExit("--instances.dataset_name is required when --instances.type=huggingface")
        rows = load_dataset_rows(source.dataset_name, source.split)
        return _filter_rows(rows, filter_=source.filter, slice_=source.slice, shuffle=source.shuffle)

    if not source.path:
        raise SystemExit("--instances.path is required when --instances.type=file")
    rows = _load_rows_from_file(Path(source.path).resolve())
    return _filter_rows(rows, filter_=source.filter, slice_=source.slice, shuffle=source.shuffle)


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


def write_yaml(path: Path, payload: dict[str, Any]) -> None:
    import yaml

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8")


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records), encoding="utf-8")


def resolve_project_path(path_str: str) -> Path:
    path = Path(path_str)
    return path.resolve() if path.is_absolute() else (PROJECT_ROOT / path).resolve()


def snapshot_run_inputs(config: RunBatchConfig, output_dir: Path) -> RunBatchConfig:
    inputs_dir = output_dir / "inputs"
    inputs_dir.mkdir(parents=True, exist_ok=True)

    system_src = resolve_project_path(config.prompts.system_file)
    compact_src = resolve_project_path(config.prompts.compact_file)
    launcher_src = resolve_project_path(config.runtime.launcher)
    system_dst = inputs_dir / "SYSTEM.md"
    compact_dst = inputs_dir / "COMPACT.md"
    launcher_dst = inputs_dir / launcher_src.name
    system_dst.write_text(system_src.read_text(encoding="utf-8"), encoding="utf-8")
    compact_dst.write_text(compact_src.read_text(encoding="utf-8"), encoding="utf-8")
    launcher_dst.write_text(launcher_src.read_text(encoding="utf-8"), encoding="utf-8")
    launcher_dst.chmod(launcher_src.stat().st_mode)
    helper_src = launcher_src.with_name("attach-swebench-helper.sh")
    if helper_src.exists():
        helper_dst = inputs_dir / helper_src.name
        helper_dst.write_text(helper_src.read_text(encoding="utf-8"), encoding="utf-8")
        helper_dst.chmod(helper_src.stat().st_mode)

    return RunBatchConfig(
        instances=config.instances,
        prompts=PromptBundleConfig(system_file=str(system_dst.resolve()), compact_file=str(compact_dst.resolve())),
        runtime=RuntimeConfig(launcher=str(launcher_dst.resolve())),
        output_dir=config.output_dir,
        suffix=config.suffix,
        env_var_path=config.env_var_path,
        model_name=config.model_name,
        run_id=config.run_id,
        num_workers=config.num_workers,
        random_delay_multiplier=config.random_delay_multiplier,
        redo_existing=config.redo_existing,
        namespace=config.namespace,
        report_dir=config.report_dir,
        cache_level=config.cache_level,
        clean=config.clean,
        force_rebuild=config.force_rebuild,
        timeout=config.timeout,
        skip_eval=config.skip_eval,
        list_instances=config.list_instances,
    )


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
    prompts: PromptBundleConfig,
    runtime: RuntimeConfig,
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
        return_code, session_id = run_batch_instance(
            llm_tty_root=PROJECT_ROOT,
            container_name=container_name,
            instance_id=instance_id,
            model_name=model_name or os.environ.get("LLM_MODEL", "llm-tty"),
            problem_statement=str(instance["problem_statement"]),
            system_path=Path(prompts.system_file),
            compact_path=Path(prompts.compact_file),
            launcher_path=Path(runtime.launcher),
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
            "session_id": session_id,
            "session_dir": str((PROJECT_ROOT / "session" / session_id).resolve()),
            "work_dir": str(paths["work_dir"]),
            "prediction_file": str(paths["prediction"]),
            "patch_file": str(paths["patch"]),
            "patch_empty": patch is None or patch.strip() == "",
        }
    finally:
        if container_name:
            remove_container(container_name)


def build_official_eval_command(config: RunBatchConfig, predictions_path: Path, instance_ids: list[str]) -> list[str]:
    report_dir = Path(config.report_dir).resolve() if config.report_dir else (predictions_path.parent / "official_eval")
    command = [
        sys.executable,
        str(PROJECT_ROOT / "swebench_harness" / "official_eval.py"),
        "--dataset-name",
        resolve_eval_dataset_name(config.instances),
        "--split",
        config.instances.split,
        "--predictions-path",
        str(predictions_path),
        "--run-id",
        str(config.run_id),
        "--max-workers",
        str(config.num_workers),
        "--cache-level",
        config.cache_level,
        "--report-dir",
        str(report_dir),
    ]
    if config.timeout:
        command.extend(["--timeout", str(config.timeout)])
    if config.namespace:
        command.extend(["--namespace", str(config.namespace)])
    if config.clean:
        command.extend(["--clean", config.clean])
    if config.force_rebuild:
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


def with_run_id(config: RunBatchConfig, run_id: str) -> RunBatchConfig:
    return RunBatchConfig(
        instances=config.instances,
        prompts=config.prompts,
        runtime=config.runtime,
        output_dir=config.output_dir,
        suffix=config.suffix,
        env_var_path=config.env_var_path,
        model_name=config.model_name,
        run_id=run_id,
        num_workers=config.num_workers,
        random_delay_multiplier=config.random_delay_multiplier,
        redo_existing=config.redo_existing,
        namespace=config.namespace,
        report_dir=config.report_dir,
        cache_level=config.cache_level,
        clean=config.clean,
        force_rebuild=config.force_rebuild,
        timeout=config.timeout,
        skip_eval=config.skip_eval,
        list_instances=config.list_instances,
    )


def resolved_run_config_payload(config: RunBatchConfig, *, selected_instance_ids: list[str]) -> dict[str, Any]:
    payload = copy.deepcopy(asdict(config))
    payload["selected_instance_ids"] = selected_instance_ids
    return payload


def main() -> int:
    config = config_from_args(parse_args())
    if config.num_workers < 1:
        raise SystemExit("--num_workers must be >= 1")
    if config.random_delay_multiplier < 0:
        raise SystemExit("--random_delay_multiplier must be >= 0")

    env_var_path = Path(config.env_var_path).resolve() if config.env_var_path else PROJECT_ROOT / ".env"
    load_dotenv(env_var_path)

    source = config.instances
    namespace = None if config.namespace == "none" else config.namespace
    selected = load_instances(source)
    if not selected:
        raise SystemExit("no instances selected")

    if config.list_instances:
        for row in selected:
            title = str(row.get("problem_statement", "")).splitlines()[0]
            print(f"{row['instance_id']}\t{row.get('repo', '')}\t{title}")
        return 0

    output_dir = Path(config.output_dir).resolve() if config.output_dir != "DEFAULT" else default_output_dir(source, config.suffix)
    output_dir.mkdir(parents=True, exist_ok=True)
    run_id = config.run_id or f"llm-tty-batch-{output_dir.name}"
    config = with_run_id(config, run_id)
    config = snapshot_run_inputs(config, output_dir)

    write_yaml(
        output_dir / "run_batch.config.yaml",
        resolved_run_config_payload(
            config,
            selected_instance_ids=[str(row["instance_id"]) for row in selected],
        ),
    )

    records: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=min(config.num_workers, len(selected))) as executor:
        futures = [
            executor.submit(
                run_instance,
                instance=row,
                output_dir=output_dir,
                run_id=run_id,
                model_name=config.model_name,
                prompts=config.prompts,
                runtime=config.runtime,
                namespace=namespace,
                force_rebuild=config.force_rebuild,
                random_delay_multiplier=config.random_delay_multiplier * max(0, config.num_workers - 1),
                redo_existing=config.redo_existing,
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
    if not predictions:
        summary["eval_skipped_reason"] = "no predictions generated"
    elif not config.skip_eval and source.type in {"swe_bench", "huggingface"}:
        summary["eval_return_code"] = subprocess.run(
            build_official_eval_command(config, predictions_path, eval_instance_ids),
            check=False,
            cwd=output_dir,
        ).returncode
    elif not config.skip_eval:
        summary["eval_skipped_reason"] = "official eval only supports dataset-backed instance sources"

    analysis = analyze_batch_dir(output_dir)
    summary["analysis_file"] = str((output_dir / "analysis.json").resolve())
    summary["analysis_completion_mode_counts"] = analysis["completion_mode_counts"]
    summary["analysis_eval_outcome_counts"] = analysis["eval_outcome_counts"]
    write_json(output_dir / "summary.json", summary)
    return int(summary.get("eval_return_code", 0))


if __name__ == "__main__":
    raise SystemExit(main())
