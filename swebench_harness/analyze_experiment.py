from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analyze one swebench_harness experiment directory and summarize failure patterns."
    )
    parser.add_argument("experiment_dir", help="Path to swebench_harness/experiments/<timestamp>")
    return parser.parse_args()


def read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            records.append(payload)
    return records


def extract_patch_files(model_patch: str) -> list[str]:
    files: list[str] = []
    for line in model_patch.splitlines():
        if line.startswith("diff --git "):
            parts = line.split()
            if len(parts) >= 4:
                files.append(parts[2][2:])
    return files


def classify_patch_type(
    *,
    status: str,
    patch_file_count: int,
    fail_to_pass_success_count: int,
    fail_to_pass_failure_count: int,
    pass_to_pass_failure_count: int,
) -> str:
    if status == "empty_patch" or patch_file_count == 0:
        return "empty"
    if pass_to_pass_failure_count > 0:
        return "broad_rewrite_with_regression" if patch_file_count > 1 else "targeted_fix_with_regression"
    if fail_to_pass_success_count > 0 and fail_to_pass_failure_count == 0:
        return "complete_fix"
    if fail_to_pass_success_count > 0 and fail_to_pass_failure_count > 0:
        return "partial_fix"
    if fail_to_pass_failure_count > 0:
        return "broad_rewrite" if patch_file_count > 1 else "narrow_fix"
    return "other"


def count_by_key(records: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for record in records:
        value = str(record.get(key, ""))
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def find_report(work_dir: Path) -> tuple[Path, dict[str, Any]] | tuple[None, None]:
    for path in sorted(work_dir.glob("**/report.json")):
        payload = read_json(path)
        if payload:
            return path, payload
    return None, None


def analyze_record(record: dict[str, Any]) -> dict[str, Any]:
    work_dir = Path(str(record["work_dir"]))
    prediction = read_json(work_dir / "prediction.json") or {}
    model_patch = str(prediction.get("model_patch", ""))
    patch_files = extract_patch_files(model_patch)
    report_path, report_payload = find_report(work_dir)

    fail_to_pass_success: list[str] = []
    fail_to_pass_failure: list[str] = []
    pass_to_pass_success: list[str] = []
    pass_to_pass_failure: list[str] = []

    if report_payload and record.get("instance_id") in report_payload:
        tests_status = report_payload[str(record["instance_id"])].get("tests_status", {})
        if isinstance(tests_status, dict):
            ftp = tests_status.get("FAIL_TO_PASS", {})
            ptp = tests_status.get("PASS_TO_PASS", {})
            if isinstance(ftp, dict):
                fail_to_pass_success = list(ftp.get("success", []))
                fail_to_pass_failure = list(ftp.get("failure", []))
            if isinstance(ptp, dict):
                pass_to_pass_success = list(ptp.get("success", []))
                pass_to_pass_failure = list(ptp.get("failure", []))

    return {
        "instance_id": record["instance_id"],
        "repeat_index": record["repeat_index"],
        "status": record["status"],
        "return_code": record["return_code"],
        "patch_file_count": len(patch_files),
        "patch_files": patch_files,
        "report_file": str(report_path) if report_path else None,
        "fail_to_pass_success_count": len(fail_to_pass_success),
        "fail_to_pass_failure_count": len(fail_to_pass_failure),
        "fail_to_pass_failure": fail_to_pass_failure,
        "pass_to_pass_success_count": len(pass_to_pass_success),
        "pass_to_pass_failure_count": len(pass_to_pass_failure),
        "pass_to_pass_failure": pass_to_pass_failure,
        "has_regression": bool(pass_to_pass_failure),
        "patch_type": classify_patch_type(
            status=str(record["status"]),
            patch_file_count=len(patch_files),
            fail_to_pass_success_count=len(fail_to_pass_success),
            fail_to_pass_failure_count=len(fail_to_pass_failure),
            pass_to_pass_failure_count=len(pass_to_pass_failure),
        ),
    }


def main() -> int:
    args = parse_args()
    experiment_dir = Path(args.experiment_dir).resolve()
    records = read_jsonl(experiment_dir / "results.jsonl")
    analyses = [analyze_record(record) for record in records]

    summary = {
        "experiment_dir": str(experiment_dir),
        "run_count": len(analyses),
        "status_counts": count_by_key(analyses, "status"),
        "patch_type_counts": count_by_key(analyses, "patch_type"),
        "regression_run_count": sum(1 for run in analyses if run["has_regression"]),
        "runs": analyses,
    }

    output_path = experiment_dir / "analysis.json"
    output_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for run in analyses:
        print(
            f"{run['instance_id']} r{int(run['repeat_index']):02d} "
            f"status={run['status']} "
            f"patch_type={run['patch_type']} "
            f"ftp={run['fail_to_pass_success_count']}/{run['fail_to_pass_success_count'] + run['fail_to_pass_failure_count']} "
            f"ptp_regressions={run['pass_to_pass_failure_count']} "
            f"remaining={run['fail_to_pass_failure']} "
            f"files={run['patch_files']}"
        )
    print(f"\nanalysis written to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
