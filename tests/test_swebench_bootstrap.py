from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from swebench_harness.bootstrap import ensure_swebench_python, install_swebench, swebench_venv_python


class SwebenchBootstrapTest(unittest.TestCase):
    def test_swebench_venv_python_points_to_repo_local_env(self) -> None:
        root = Path("/repo")
        self.assertEqual(swebench_venv_python(root), Path("/repo/.venv-swebench/bin/python"))

    def test_install_swebench_requires_uv(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir, patch("swebench_harness.bootstrap.shutil.which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "uv"):
                install_swebench(Path(tmpdir))

    def test_ensure_swebench_python_reuses_existing_repo_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            python_path = swebench_venv_python(root)
            python_path.parent.mkdir(parents=True, exist_ok=True)
            python_path.write_text("", encoding="utf-8")
            with (
                patch("swebench_harness.bootstrap.current_python_has_swebench", return_value=False),
                patch("swebench_harness.bootstrap.python_has_swebench", return_value=True),
            ):
                resolved = ensure_swebench_python(root)

        self.assertEqual(resolved, python_path)

    def test_ensure_swebench_python_installs_when_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            python_path = swebench_venv_python(root)
            with (
                patch("swebench_harness.bootstrap.current_python_has_swebench", return_value=False),
                patch("swebench_harness.bootstrap.install_swebench", return_value=python_path) as install,
            ):
                resolved = ensure_swebench_python(root)

        install.assert_called_once_with(root)
        self.assertEqual(resolved, python_path)


if __name__ == "__main__":
    unittest.main()
