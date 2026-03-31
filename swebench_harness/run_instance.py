from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys


def build_task_prompt(problem_statement: str) -> str:
    statement = problem_statement.strip()
    if not statement:
        raise ValueError("problem statement is empty")
    return "\n\n".join(
        [
            "You are working on a SWE-bench-style software repair task.",
            "Requirements:",
            "- Inspect the repository and the relevant code first, then make the smallest necessary change.",
            "- You may run tests or verification commands that are directly relevant to the issue.",
            "- Every reply must be a raw shell command only. Do not output markdown, code fences, explanations, or `>` / `$` prefixes.",
            "- The final answer must be reflected in the current repository worktree. Do not output a natural-language summary.",
            "- As soon as you are confident the change is complete, call escape immediately.",
            "Problem statement:",
            statement,
        ]
    )


def git_diff(repo_path: Path) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo_path), "diff", "--binary"],
        check=True,
        text=True,
        capture_output=True,
    )
    return result.stdout


def build_prediction_record(*, instance_id: str, model_name_or_path: str, patch: str) -> dict[str, str]:
    return {
        "instance_id": instance_id,
        "model_name_or_path": model_name_or_path,
        "model_patch": patch,
    }


def run_llm_tty(
    *,
    repo_path: Path,
    prompt: str,
    llm_tty_root: Path,
    image: str,
    system_path: Path,
    compact_path: Path,
) -> int:
    launcher_path = llm_tty_root / "swebench_harness" / "start-swebench-docker.sh"
    command = [
        sys.executable,
        "-m",
        "llm_tty.main",
        "--launcher",
        " ".join([shlex.quote(str(launcher_path)), shlex.quote(str(repo_path)), shlex.quote(image)]),
        "--system-file",
        str(system_path),
        "--compact-file",
        str(compact_path),
        "--suppress-print-tell-message",
        "__LLM_TTY_ESCAPE__",
        "-p",
        prompt,
    ]
    process = subprocess.run(command, cwd=llm_tty_root)
    return process.returncode


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run one SWE-bench style task with llm-tty and export the resulting patch.")
    parser.add_argument("--repo", required=True, help="Path to the isolated task repository.")
    parser.add_argument("--problem-statement-file", required=True, help="Text file containing the task issue/problem statement.")
    parser.add_argument("--patch-output", required=True, help="Path to write the exported patch.")
    parser.add_argument("--image", default="python:3.10-slim", help="Docker image used as the agent runtime environment.")
    parser.add_argument("--instance-id", help="Optional SWE-bench instance id.")
    parser.add_argument("--predictions-output", help="Optional path to write one SWE-bench predictions JSON record.")
    parser.add_argument("--model-name", default=os.environ.get("LLM_MODEL", "llm-tty"), help="Value written into model_name_or_path when predictions are exported.")
    parser.add_argument("--llm-tty-root", default=str(Path(__file__).resolve().parent.parent), help="Path to the llm-tty project root.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    llm_tty_root = Path(args.llm_tty_root).resolve()
    repo_path = Path(args.repo).resolve()
    problem_statement = Path(args.problem_statement_file).read_text(encoding="utf-8")
    patch_output = Path(args.patch_output).resolve()

    system_path = llm_tty_root / "swebench_harness" / "SYSTEM.md"
    compact_path = llm_tty_root / "swebench_harness" / "COMPACT.md"

    return_code = run_llm_tty(
        repo_path=repo_path,
        prompt=build_task_prompt(problem_statement),
        llm_tty_root=llm_tty_root,
        image=args.image,
        system_path=system_path,
        compact_path=compact_path,
    )
    if return_code != 0:
        return return_code

    patch = git_diff(repo_path)
    patch_output.parent.mkdir(parents=True, exist_ok=True)
    patch_output.write_text(patch, encoding="utf-8")

    if args.predictions_output:
        if not args.instance_id:
            raise SystemExit("--instance-id is required when --predictions-output is set")
        record = build_prediction_record(
            instance_id=args.instance_id,
            model_name_or_path=args.model_name,
            patch=patch,
        )
        predictions_output = Path(args.predictions_output).resolve()
        predictions_output.parent.mkdir(parents=True, exist_ok=True)
        predictions_output.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
