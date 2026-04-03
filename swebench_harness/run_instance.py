from __future__ import annotations

import json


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
