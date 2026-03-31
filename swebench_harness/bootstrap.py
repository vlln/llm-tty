from __future__ import annotations

import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys


def swebench_venv_python(project_root: Path) -> Path:
    return project_root / ".venv-swebench" / "bin" / "python"


def current_python_has_swebench() -> bool:
    return importlib.util.find_spec("swebench") is not None


def python_has_swebench(python_executable: Path) -> bool:
    result = subprocess.run(
        [
            str(python_executable),
            "-c",
            "import importlib.util, sys; raise SystemExit(0 if importlib.util.find_spec('swebench') else 1)",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def install_swebench(project_root: Path) -> Path:
    uv = shutil.which("uv")
    if uv is None:
        raise RuntimeError("official `swebench` package is required, but `uv` is not installed; install uv first")

    python_executable = swebench_venv_python(project_root)
    subprocess.run([uv, "venv", str(project_root / ".venv-swebench")], check=True)
    subprocess.run([uv, "pip", "install", "--python", str(python_executable), "swebench"], check=True)
    return python_executable


def ensure_swebench_python(project_root: Path) -> Path:
    if current_python_has_swebench():
        return Path(sys.executable).resolve()

    python_executable = swebench_venv_python(project_root)
    if python_executable.exists() and python_has_swebench(python_executable):
        return python_executable

    return install_swebench(project_root)


def maybe_reexec_with_swebench(project_root: Path) -> None:
    target = ensure_swebench_python(project_root)
    if target == Path(sys.executable).resolve():
        return
    raise SystemExit(subprocess.run([str(target), *sys.argv], check=False, cwd=project_root).returncode)
