import os
import unittest
from pathlib import Path

from llm_tty.environment import resolve_environment


class EnvironmentResolutionTest(unittest.TestCase):
    def test_local_default_uses_builtin_local_launcher(self) -> None:
        default_shell = os.environ.get("SHELL", "/bin/bash")
        project_root = Path("/home/vlln/Project/llm-tty")
        spec = resolve_environment(
            launcher_text=None,
            program_text=None,
            bootstrap_text=None,
            cwd="/tmp/demo",
            tell_port=9999,
            project_root=project_root,
        )

        self.assertEqual(spec.command, [default_shell, "-lc", str(project_root / "bin" / "start-local.sh")])
        self.assertEqual(spec.env["LLM_TTY_TELL_URL"], "127.0.0.1:9999")
        self.assertEqual(spec.env["LLM_TTY_CWD"], "/tmp/demo")
        self.assertEqual(spec.escape_name, "tell")
        self.assertEqual(spec.escape_marker, "tell=")
        self.assertEqual(spec.tell_server_host, "127.0.0.1")
        self.assertEqual(spec.display_name, "local")
        self.assertIsNone(spec.ready_command)

    def test_local_launcher_receives_program_and_bootstrap_via_env(self) -> None:
        default_shell = os.environ.get("SHELL", "/bin/bash")
        project_root = Path("/home/vlln/Project/llm-tty")
        spec = resolve_environment(
            launcher_text=None,
            program_text="python3 -q",
            bootstrap_text="echo ready",
            cwd="/tmp/demo",
            tell_port=9999,
            project_root=project_root,
        )

        self.assertEqual(spec.command, [default_shell, "-lc", str(project_root / "bin" / "start-local.sh")])
        self.assertEqual(spec.env["LLM_TTY_PROGRAM"], "python3 -q")
        self.assertEqual(spec.env["LLM_TTY_BOOTSTRAP"], "echo ready")
        self.assertEqual(spec.env["LLM_TTY_CWD"], "/tmp/demo")
        self.assertEqual(spec.env["LLM_TTY_TELL_URL"], "127.0.0.1:9999")

    def test_launcher_environment_exports_expected_variables(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        spec = resolve_environment(
            launcher_text="./scripts/start-remote-env.sh",
            program_text="/bin/bash -i",
            bootstrap_text="echo ready",
            cwd="/workspace",
            tell_port=9999,
            project_root=project_root,
        )

        self.assertEqual(spec.command, [os.environ.get("SHELL", "/bin/bash"), "-lc", "./scripts/start-remote-env.sh"])
        self.assertEqual(spec.env["LLM_TTY_TELL_URL"], "127.0.0.1:9999")
        self.assertEqual(spec.env["LLM_TTY_PROGRAM"], "/bin/bash -i")
        self.assertEqual(spec.env["LLM_TTY_BOOTSTRAP"], "echo ready")
        self.assertEqual(spec.env["LLM_TTY_CWD"], "/workspace")
        self.assertEqual(spec.escape_name, "tell")
        self.assertEqual(spec.tell_server_host, "0.0.0.0")


if __name__ == "__main__":
    unittest.main()
