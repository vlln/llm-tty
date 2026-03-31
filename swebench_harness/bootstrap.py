from __future__ import annotations

import importlib.util
from pathlib import Path


def ensure_swebench_installed(project_root: Path) -> None:
    del project_root
    if importlib.util.find_spec("swebench") is None:
        raise RuntimeError(
            "official `swebench` package is required; install it first using the official SWE-bench setup instructions, then rerun the command"
        )
