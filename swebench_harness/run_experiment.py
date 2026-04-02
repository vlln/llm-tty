from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parent.parent
RUN_PIPELINE_PATH = PROJECT_ROOT / "swebench_harness" / "run_pipeline.py"
EXCLUDED_JSON_NAMES = {
    "agent_input.json",
    "eval_metadata.json",
    "manifest.json",
    "prediction.json",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run a repeatable SWE-bench experiment over a fixed set of instances and summarize the outcomes."
    )
    parser.add_argument(
        "--instance-id",
        action="append",
        default=[],
        help="Instance id to include. Repeat as needed.",
    )
    parser.add_argument(
        "--instances-file",
        help="Optional text file listing one instance id per line.",
    )
    parser.add_argument(
        "--repeats",
        type=int,
        default=1,
        help="Number of repeated runs per instance.",
    )
    parser.add_argument(
        "--output-dir",
        help="Experiment output directory. Defaults to swebench_harness/experiments/<timestamp>/",
    )
    parser.add_argument("--dataset-name", default="princeton-nlp/SWE-bench_Lite", help="Official dataset name.")
    parser.add_argument("--split", default="test", help="Dataset split.")
    parser.add_argument("--model-name", help="Optional model_name_or_path override written into predictions.")
    parser.add_argument("--run-id-prefix", default="llm-tty-exp", help="Prefix used when building per-run official eval run ids.")
    parser.add_argument("--max-workers", default="1", help="Value forwarded to the official harness.")
    parser.add_argument("--timeout", help="Optional per-instance timeout in seconds for the official harness.")
    parser.add_argument(
        "--eval-mode",
        choices=("auto", "remote", "local-build"),
        default="auto",
        help='Official eval mode forwarded to run_pipeline.py.',
    )
    parser.add_argument(
        "--official-arg",
        action="append",
        default=[],
        help="Extra raw argument token forwarded to official_eval.py. Repeat as needed.",
    )
    parser.add_argument("--skip-eval", action="store_true", help="Run the agent only and skip official eval.")
    return parser.parse_args()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def default_output_dir() -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return PROJECT_ROOT / "swebench_harness" / "experiments" / stamp


def load_instance_ids(args: argparse.Namespace) -> list[str]:
    instance_ids = list(args.instance_id)
    if args.instances_file:
        file_path = Path(args.instances_file).resolve()
        for line in file_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            instance_ids.append(stripped)

    seen: set[str] = set()
    ordered: list[str] = []
    for instance_id in instance_ids:
        if instance_id not in seen:
            seen.add(instance_id)
            ordered.append(instance_id)
    if not ordered:
        raise SystemExit("at least one --instance-id or --instances-file entry is required")
    return ordered


def ensure_prerequisites(*, skip_eval: bool) -> None:
    if importlib.util.find_spec("swebench") is None:
        raise SystemExit(
            "official `swebench` package is not installed in the current Python environment. "
            "Install it before running SWE-bench experiments."
        )


def build_pipeline_command(
    *,
    args: argparse.Namespace,
    instance_id: str,
    repeat_index: int,
    work_dir: Path,
) -> list[str]:
    command = [
        sys.executable,
        str(RUN_PIPELINE_PATH),
        "--instance-id",
        instance_id,
        "--work-dir",
        str(work_dir),
        "--dataset-name",
        args.dataset_name,
        "--split",
        args.split,
        "--run-id",
        f"{args.run_id_prefix}-{instance_id}-r{repeat_index:02d}",
        "--max-workers",
        str(args.max_workers),
        "--eval-mode",
        args.eval_mode,
    ]
    if args.model_name:
        command.extend(["--model-name", args.model_name])
    if args.timeout:
        command.extend(["--timeout", str(args.timeout)])
    if args.skip_eval:
        command.append("--skip-eval")
    for official_arg in args.official_arg:
        command.extend(["--official-arg", official_arg])
    return command


def read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def find_eval_summary(work_dir: Path) -> tuple[Path, dict[str, Any]] | tuple[None, None]:
    candidates = sorted(
        path for path in work_dir.glob("*.json") if path.name not in EXCLUDED_JSON_NAMES
    )
    for candidate in candidates:
        data = read_json(candidate)
        if data and "resolved_instances" in data and "unresolved_instances" in data:
            return candidate, data
    return None, None


def detect_patch_empty(work_dir: Path) -> bool:
    patch_path = work_dir / "model.patch"
    if patch_path.exists():
        return patch_path.read_text(encoding="utf-8").strip() == ""
    prediction = read_json(work_dir / "prediction.json")
    if not prediction:
        return False
    return str(prediction.get("model_patch", "")).strip() == ""


def classify_run(*, return_code: int, skip_eval: bool, eval_summary: dict[str, Any] | None, patch_empty: bool) -> str:
    if patch_empty or return_code == 3:
        return "empty_patch"
    if skip_eval and return_code == 0:
        return "completed_no_eval"
    if eval_summary:
        if int(eval_summary.get("resolved_instances", 0)) > 0:
            return "resolved"
        if int(eval_summary.get("unresolved_instances", 0)) > 0:
            return "unresolved"
        if int(eval_summary.get("error_instances", 0)) > 0:
            return "run_error"
    if return_code == 0:
        return "completed_without_summary"
    return "run_error"


def summarize_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    status_counts = Counter(record["status"] for record in records)
    by_instance: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        by_instance[record["instance_id"]].append(record)

    instance_summary: dict[str, Any] = {}
    for instance_id, instance_records in sorted(by_instance.items()):
        counts = Counter(record["status"] for record in instance_records)
        instance_summary[instance_id] = {
            "runs": len(instance_records),
            "status_counts": dict(sorted(counts.items())),
            "resolved_rate": counts.get("resolved", 0) / len(instance_records),
            "return_codes": sorted({int(record["return_code"]) for record in instance_records}),
        }

    return {
        "total_runs": len(records),
        "status_counts": dict(sorted(status_counts.items())),
        "instance_count": len(instance_summary),
        "instances": instance_summary,
    }


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    lines = [json.dumps(record, ensure_ascii=False) for record in records]
    path.write_text(("\n".join(lines) + "\n") if lines else "", encoding="utf-8")


def main() -> int:
    args = parse_args()
    if args.repeats < 1:
        raise SystemExit("--repeats must be >= 1")

    ensure_prerequisites(skip_eval=args.skip_eval)
    instance_ids = load_instance_ids(args)
    output_dir = Path(args.output_dir).resolve() if args.output_dir else default_output_dir()
    runs_dir = output_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)

    manifest = {
        "created_at": utc_now_iso(),
        "dataset_name": args.dataset_name,
        "split": args.split,
        "instance_ids": instance_ids,
        "repeats": args.repeats,
        "skip_eval": args.skip_eval,
        "eval_mode": args.eval_mode,
        "model_name": args.model_name,
        "run_id_prefix": args.run_id_prefix,
        "max_workers": str(args.max_workers),
        "timeout": args.timeout,
        "official_args": list(args.official_arg),
    }
    write_json(output_dir / "experiment_manifest.json", manifest)

    records: list[dict[str, Any]] = []
    total_runs = len(instance_ids) * args.repeats
    completed = 0

    for instance_id in instance_ids:
        for repeat_index in range(1, args.repeats + 1):
            completed += 1
            work_dir = runs_dir / instance_id / f"run-{repeat_index:02d}"
            work_dir.parent.mkdir(parents=True, exist_ok=True)

            print(
                f"[run_experiment] ({completed}/{total_runs}) {instance_id} repeat {repeat_index}/{args.repeats}",
                file=sys.stderr,
            )

            started_at = utc_now_iso()
            command = build_pipeline_command(
                args=args,
                instance_id=instance_id,
                repeat_index=repeat_index,
                work_dir=work_dir,
            )
            return_code = subprocess.run(command, check=False, cwd=PROJECT_ROOT).returncode
            finished_at = utc_now_iso()

            eval_summary_path, eval_summary = find_eval_summary(work_dir)
            patch_empty = detect_patch_empty(work_dir)
            status = classify_run(
                return_code=return_code,
                skip_eval=args.skip_eval,
                eval_summary=eval_summary,
                patch_empty=patch_empty,
            )

            record = {
                "instance_id": instance_id,
                "repeat_index": repeat_index,
                "status": status,
                "return_code": return_code,
                "started_at": started_at,
                "finished_at": finished_at,
                "work_dir": str(work_dir),
                "patch_empty": patch_empty,
                "eval_summary_file": str(eval_summary_path) if eval_summary_path else None,
                "eval_summary": eval_summary,
            }
            records.append(record)
            write_jsonl(output_dir / "results.jsonl", records)
            write_json(output_dir / "summary.json", summarize_records(records))

            if status == "run_error" and return_code != 0 and eval_summary is None and not patch_empty:
                print(
                    "[run_experiment] stopping early after an environment-level run error. "
                    f"Inspect artifacts under {work_dir}.",
                    file=sys.stderr,
                )
                return return_code

    print(f"[run_experiment] wrote experiment artifacts to {output_dir}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
