from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from time import time_ns

from swebench_harness.instance_runtime import export_git_diff


def build_task_prompt(problem_statement: str) -> str:
    statement = problem_statement.strip()
    if not statement:
        raise ValueError("problem statement is empty")
    return (
        "TASK CONTEXT\n"
        "The text below is a problem report from the benchmark. It describes observed symptoms, expectations, and reproduction notes.\n"
        "Treat it as evidence about the bug, not as a complete or exhaustive fix plan.\n"
        "Use the repository's actual code, existing tests, and observed runtime behavior as the ground truth.\n"
        "If the repository's relevant tests show a broader or slightly different failure surface than the report's first symptom, follow the repository evidence.\n\n"
        "PROBLEM REPORT\n"
        f"{statement}"
    )


def build_prediction_record(*, instance_id: str, model_name_or_path: str, patch: str) -> dict[str, str]:
    return {
        "instance_id": instance_id,
        "model_name_or_path": model_name_or_path,
        "model_patch": patch,
    }


def run_llm_tty(
    *,
    prompt: str,
    llm_tty_root: Path,
    container_name: str,
    system_path: Path,
    compact_path: Path,
    session_id: str,
) -> int:
    launcher_path = llm_tty_root / "swebench_harness" / "attach-swebench-instance.sh"
    command = [
        sys.executable,
        "-m",
        "llm_tty.main",
        "--run-session-id",
        session_id,
        "--launcher",
        " ".join([shlex.quote(str(launcher_path)), shlex.quote(container_name)]),
        "--system-file",
        str(system_path),
        "--compact-file",
        str(compact_path),
        "--suppress-print-tell-message",
        "__LLM_TTY_ESCAPE__",
        "-p",
        prompt,
    ]
    return subprocess.run(command, cwd=llm_tty_root, check=False).returncode


def run_batch_instance(
    *,
    llm_tty_root: Path,
    container_name: str,
    instance_id: str,
    model_name: str,
    problem_statement: str,
    patch_output: Path,
    prediction_output: Path,
) -> tuple[int, str]:
    session_id = f"swebench-{instance_id}-{time_ns()}"
    return_code = run_llm_tty(
        prompt=build_task_prompt(problem_statement),
        llm_tty_root=llm_tty_root,
        container_name=container_name,
        system_path=llm_tty_root / "swebench_harness" / "SYSTEM.md",
        compact_path=llm_tty_root / "swebench_harness" / "COMPACT.md",
        session_id=session_id,
    )
    if return_code != 0:
        return return_code, session_id

    patch = export_git_diff(container_name=container_name)
    patch_output.parent.mkdir(parents=True, exist_ok=True)
    patch_output.write_text(patch, encoding="utf-8")

    prediction_output.parent.mkdir(parents=True, exist_ok=True)
    prediction_output.write_text(
        json.dumps(
            build_prediction_record(
                instance_id=instance_id,
                model_name_or_path=model_name or os.environ.get("LLM_MODEL", "llm-tty"),
                patch=patch,
            ),
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return 0, session_id
