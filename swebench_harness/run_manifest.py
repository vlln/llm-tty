from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from swebench_harness.paths import batch_output_dir
from swebench_harness.run_instance import build_prediction_record, git_diff, run_llm_tty, build_task_prompt


def load_manifest(path: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for lineno, line in enumerate(handle, start=1):
            text = line.strip()
            if not text:
                continue
            try:
                record = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ValueError(f"manifest line {lineno} is not valid JSON") from exc
            if not isinstance(record, dict):
                raise ValueError(f"manifest line {lineno} must be a JSON object")
            entries.append(record)
    return entries


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a batch of SWE-bench style tasks from a local JSONL manifest.")
    parser.add_argument("--manifest", required=True, help="JSONL manifest path.")
    parser.add_argument("--output-dir", help="Directory for per-instance patch files and logs. Defaults to swebench_harness/runtime/batch_runs/<manifest_stem>.")
    parser.add_argument("--predictions-jsonl", help="Optional aggregated predictions JSONL output path.")
    parser.add_argument("--model-name", default=None, help="Override model_name_or_path in predictions.")
    parser.add_argument("--llm-tty-root", default=str(Path(__file__).resolve().parent.parent), help="Path to the llm-tty project root.")
    parser.add_argument("--image", default="python:3.10-slim", help="Docker image used as the agent runtime environment.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    llm_tty_root = Path(args.llm_tty_root).resolve()
    manifest_path = Path(args.manifest).resolve()
    output_dir = Path(args.output_dir).resolve() if args.output_dir else batch_output_dir(manifest_path)
    output_dir.mkdir(parents=True, exist_ok=True)

    system_path = llm_tty_root / "swebench_harness" / "SYSTEM.md"
    compact_path = llm_tty_root / "swebench_harness" / "COMPACT.md"

    predictions: list[dict[str, str]] = []
    for record in load_manifest(manifest_path):
        instance_id = str(record["instance_id"])
        repo_path = Path(str(record["repo"])).resolve()
        problem_statement_file = Path(str(record["problem_statement_file"])).resolve()
        patch_path = output_dir / f"{instance_id}.patch"
        status_path = output_dir / f"{instance_id}.status.json"

        prompt = build_task_prompt(problem_statement_file.read_text(encoding="utf-8"))
        return_code = run_llm_tty(
            repo_path=repo_path,
            prompt=prompt,
            llm_tty_root=llm_tty_root,
            image=args.image,
            system_path=system_path,
            compact_path=compact_path,
        )

        patch = git_diff(repo_path) if return_code == 0 else ""
        patch_path.write_text(patch, encoding="utf-8")
        status_path.write_text(
            json.dumps(
                {
                    "instance_id": instance_id,
                    "repo": str(repo_path),
                    "problem_statement_file": str(problem_statement_file),
                    "exit_code": return_code,
                    "patch_path": str(patch_path),
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

        if return_code == 0:
            predictions.append(
                build_prediction_record(
                    instance_id=instance_id,
                    model_name_or_path=(args.model_name or record.get("model_name") or "llm-tty"),
                    patch=patch,
                )
            )

    if args.predictions_jsonl:
        predictions_path = Path(args.predictions_jsonl).resolve()
        predictions_path.parent.mkdir(parents=True, exist_ok=True)
        with predictions_path.open("w", encoding="utf-8") as handle:
            for record in predictions:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
