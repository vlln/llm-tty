from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parent.parent
RUN_EVALUATION_LOG_DIR = PROJECT_ROOT / "logs" / "run_evaluation"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Analyze one swebench_harness batch directory and summarize official eval plus llm-tty behavior.")
    parser.add_argument("batch_dir", help="Path to swebench_harness/batches/<batch-id>")
    return parser.parse_args()


def read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def read_yaml(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    import yaml

    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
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


def find_aggregate_report(*, batch_dir: Path, run_id: str) -> tuple[Path | None, dict[str, Any] | None]:
    candidates = sorted(batch_dir.glob(f"*{run_id}.json"))
    for path in candidates:
        payload = read_json(path)
        if payload is not None and "submitted_ids" in payload:
            return path, payload
    return None, None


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


def find_official_report(*, run_id: str, model_name_or_path: str, instance_id: str) -> tuple[Path | None, dict[str, Any] | None]:
    report_path = RUN_EVALUATION_LOG_DIR / run_id / model_name_or_path.replace("/", "__") / instance_id / "report.json"
    payload = read_json(report_path)
    if payload is not None:
        return report_path, payload
    return None, None


def summarize_session(session_dir: Path | None) -> dict[str, Any]:
    if session_dir is None or not session_dir.exists():
        return {
            "session_exists": False,
            "tty_input_count": 0,
            "escape_attempt_count": 0,
            "escape_command_not_found_count": 0,
            "shell_exit_count": 0,
            "completion_mode": "missing",
            "session_exit_code": None,
        }

    events = read_jsonl(session_dir / "events.jsonl")
    tty_inputs = [event for event in events if str(event.get("type")) == "tty.input" and isinstance(event.get("data"), dict)]
    tty_outputs = [event for event in events if str(event.get("type")) == "tty.output" and isinstance(event.get("data"), dict)]
    session_end = next((event for event in reversed(events) if str(event.get("type")) == "session.ended"), None)

    escape_attempt_count = 0
    shell_exit_count = 0
    for event in tty_inputs:
        raw_text = str(event["data"].get("raw_text", "")).strip()
        if raw_text.startswith("escape "):
            escape_attempt_count += 1
        if raw_text == "exit":
            shell_exit_count += 1

    escape_command_not_found_count = sum(
        1 for event in tty_outputs if "escape: command not found" in str(event["data"].get("clean_text", "") or event["data"].get("raw_text", ""))
    )
    session_exit_code = None
    if isinstance(session_end, dict) and isinstance(session_end.get("data"), dict):
        value = session_end["data"].get("exit_code")
        session_exit_code = int(value) if isinstance(value, int) else None

    if escape_attempt_count > 0 and escape_command_not_found_count == 0 and session_exit_code == 0:
        completion_mode = "escape"
    elif escape_attempt_count > 0 and escape_command_not_found_count > 0 and shell_exit_count > 0:
        completion_mode = "escape_failed_then_exit"
    elif shell_exit_count > 0:
        completion_mode = "exit"
    elif session_exit_code == 0:
        completion_mode = "clean_exit"
    else:
        completion_mode = "other"

    return {
        "session_exists": True,
        "tty_input_count": len(tty_inputs),
        "escape_attempt_count": escape_attempt_count,
        "escape_command_not_found_count": escape_command_not_found_count,
        "shell_exit_count": shell_exit_count,
        "completion_mode": completion_mode,
        "session_exit_code": session_exit_code,
    }


def analyze_record(
    *,
    batch_dir: Path,
    run_id: str,
    aggregate_report: dict[str, Any] | None,
    record: dict[str, Any],
) -> dict[str, Any]:
    work_dir = Path(str(record["work_dir"]))
    prediction = read_json(Path(str(record["prediction_file"]))) or {}
    model_patch = str(prediction.get("model_patch", ""))
    model_name_or_path = str(prediction.get("model_name_or_path", "llm-tty"))
    patch_files = extract_patch_files(model_patch)

    report_path, report_payload = find_official_report(
        run_id=run_id,
        model_name_or_path=model_name_or_path,
        instance_id=str(record["instance_id"]),
    )

    fail_to_pass_success: list[str] = []
    fail_to_pass_failure: list[str] = []
    pass_to_pass_success: list[str] = []
    pass_to_pass_failure: list[str] = []
    resolved = False
    if report_payload and record.get("instance_id") in report_payload:
        instance_report = report_payload[str(record["instance_id"])]
        resolved = bool(instance_report.get("resolved"))
        tests_status = instance_report.get("tests_status", {})
        if isinstance(tests_status, dict):
            ftp = tests_status.get("FAIL_TO_PASS", {})
            ptp = tests_status.get("PASS_TO_PASS", {})
            if isinstance(ftp, dict):
                fail_to_pass_success = list(ftp.get("success", []))
                fail_to_pass_failure = list(ftp.get("failure", []))
            if isinstance(ptp, dict):
                pass_to_pass_success = list(ptp.get("success", []))
                pass_to_pass_failure = list(ptp.get("failure", []))

    session_dir = Path(str(record["session_dir"])).resolve() if record.get("session_dir") else None
    session_summary = summarize_session(session_dir)
    instance_id = str(record["instance_id"])
    if resolved:
        eval_outcome = "resolved"
    elif report_payload is not None:
        eval_outcome = "unresolved"
    elif aggregate_report is not None:
        submitted_ids = set(str(item) for item in aggregate_report.get("submitted_ids", []))
        completed_ids = set(str(item) for item in aggregate_report.get("completed_ids", []))
        unresolved_ids = set(str(item) for item in aggregate_report.get("unresolved_ids", []))
        resolved_ids = set(str(item) for item in aggregate_report.get("resolved_ids", []))
        empty_patch_ids = set(str(item) for item in aggregate_report.get("empty_patch_ids", []))
        error_ids = set(str(item) for item in aggregate_report.get("error_ids", []))
        if instance_id in resolved_ids:
            eval_outcome = "resolved"
        elif instance_id in unresolved_ids:
            eval_outcome = "unresolved"
        elif instance_id in empty_patch_ids:
            eval_outcome = "not_evaluated"
        elif instance_id in error_ids:
            eval_outcome = "eval_error"
        elif instance_id in submitted_ids and instance_id not in completed_ids:
            eval_outcome = "eval_incomplete"
        else:
            eval_outcome = "eval_error"
    elif str(record["status"]) in {"run_error", "empty_patch", "skipped"}:
        eval_outcome = "not_evaluated"
    else:
        eval_outcome = "eval_error"

    return {
        "instance_id": record["instance_id"],
        "repo": record.get("repo", ""),
        "status": record["status"],
        "return_code": record["return_code"],
        "session_id": record.get("session_id"),
        "session_dir": str(session_dir) if session_dir is not None else None,
        "patch_file_count": len(patch_files),
        "patch_files": patch_files,
        "report_file": str(report_path) if report_path else None,
        "eval_outcome": eval_outcome,
        "resolved": resolved,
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
        **session_summary,
    }


def analyze_batch_dir(batch_dir: Path) -> dict[str, Any]:
    batch_dir = batch_dir.resolve()
    run_config = read_yaml(batch_dir / "run_batch.config.yaml") or {}
    run_id = str(run_config.get("run_id") or f"llm-tty-batch-{batch_dir.name}")
    records = read_jsonl(batch_dir / "results.jsonl")
    aggregate_report_path, aggregate_report = find_aggregate_report(batch_dir=batch_dir, run_id=run_id)
    analyses = [
        analyze_record(
            batch_dir=batch_dir,
            run_id=run_id,
            aggregate_report=aggregate_report,
            record=record,
        )
        for record in records
    ]

    summary = {
        "batch_dir": str(batch_dir),
        "run_id": run_id,
        "run_config_file": str((batch_dir / "run_batch.config.yaml").resolve()),
        "aggregate_report_file": str(aggregate_report_path) if aggregate_report_path else None,
        "run_count": len(analyses),
        "status_counts": count_by_key(analyses, "status"),
        "eval_outcome_counts": count_by_key(analyses, "eval_outcome"),
        "patch_type_counts": count_by_key(analyses, "patch_type"),
        "completion_mode_counts": count_by_key(analyses, "completion_mode"),
        "regression_run_count": sum(1 for run in analyses if run["has_regression"]),
        "successful_escape_runs": sum(1 for run in analyses if run["completion_mode"] == "escape"),
        "escape_failure_runs": sum(1 for run in analyses if run["escape_command_not_found_count"] > 0),
        "shell_exit_runs": sum(1 for run in analyses if run["shell_exit_count"] > 0),
        "runs": analyses,
    }

    output_path = batch_dir / "analysis.json"
    output_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    args = parse_args()
    summary = analyze_batch_dir(Path(args.batch_dir))
    for run in summary["runs"]:
        print(
            f"{run['instance_id']} "
            f"status={run['status']} "
            f"eval={run['eval_outcome']} "
            f"patch_type={run['patch_type']} "
            f"completion={run['completion_mode']} "
            f"ftp={run['fail_to_pass_success_count']}/{run['fail_to_pass_success_count'] + run['fail_to_pass_failure_count']} "
            f"ptp_regressions={run['pass_to_pass_failure_count']} "
            f"remaining={run['fail_to_pass_failure']} "
            f"files={run['patch_files']}"
        )
    print(f"\nanalysis written to {Path(summary['batch_dir']) / 'analysis.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
