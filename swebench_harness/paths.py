from __future__ import annotations

from pathlib import Path


HARNESS_ROOT = Path(__file__).resolve().parent
ASSETS_ROOT = HARNESS_ROOT / "assets"
RUNTIME_ROOT = HARNESS_ROOT / "runtime"
INSTANCES_ROOT = ASSETS_ROOT / "instances"
BATCH_RUNS_ROOT = RUNTIME_ROOT / "batch_runs"
EVAL_REPORTS_ROOT = RUNTIME_ROOT / "eval_reports"


def instance_dir(instance_id: str) -> Path:
    return INSTANCES_ROOT / instance_id


def batch_output_dir(manifest_path: Path) -> Path:
    return BATCH_RUNS_ROOT / manifest_path.stem


def eval_report_dir(run_id: str) -> Path:
    return EVAL_REPORTS_ROOT / run_id
