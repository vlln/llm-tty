import os
import unittest

from llm_tty.environment import build_program_script, resolve_environment


class EnvironmentResolutionTest(unittest.TestCase):
    def test_local_default_shell_sets_tell_env_and_ready_command(self) -> None:
        default_shell = os.environ.get("SHELL", "/bin/bash")
        spec = resolve_environment(
            launcher_text=None,
            program_text=None,
            bootstrap_text=None,
            cwd="/tmp/demo",
            tell_port=9999,
        )

        self.assertEqual(spec.command, [default_shell, "-i"])
        self.assertEqual(spec.env["LLM_TTY_TELL_URL"], "127.0.0.1:9999")
        self.assertEqual(spec.cwd, "/tmp/demo")
        self.assertEqual(spec.escape_name, "tell")
        self.assertEqual(spec.escape_marker, "tell=")
        self.assertEqual(spec.tell_server_host, "127.0.0.1")
        self.assertIn("curl -X POST 127.0.0.1:9999", spec.ready_command)

    def test_local_bootstrap_wraps_program_in_shell_script(self) -> None:
        default_shell = os.environ.get("SHELL", "/bin/bash")
        spec = resolve_environment(
            launcher_text=None,
            program_text="python3 -q",
            bootstrap_text="echo ready",
            cwd="/tmp/demo",
            tell_port=9999,
        )

        self.assertEqual(spec.command[:2], [default_shell, "-lc"])
        self.assertIn("cd /tmp/demo", spec.command[2])
        self.assertIn("export LLM_TTY_TELL_URL=127.0.0.1:9999", spec.command[2])
        self.assertIn("echo ready", spec.command[2])
        self.assertIn("exec python3 -q", spec.command[2])
        self.assertEqual(spec.env, {})
        self.assertIsNone(spec.cwd)

    def test_launcher_environment_exports_expected_variables(self) -> None:
        spec = resolve_environment(
            launcher_text="./scripts/start-remote-env.sh",
            program_text="/bin/bash -i",
            bootstrap_text="echo ready",
            cwd="/workspace",
            tell_port=9999,
        )

        self.assertEqual(spec.command, [os.environ.get("SHELL", "/bin/bash"), "-lc", "./scripts/start-remote-env.sh"])
        self.assertEqual(spec.env["LLM_TTY_TELL_URL"], "127.0.0.1:9999")
        self.assertEqual(spec.env["LLM_TTY_PROGRAM"], "/bin/bash -i")
        self.assertEqual(spec.env["LLM_TTY_BOOTSTRAP"], "echo ready")
        self.assertEqual(spec.env["LLM_TTY_CWD"], "/workspace")
        self.assertEqual(spec.escape_name, "tell")
        self.assertEqual(spec.tell_server_host, "0.0.0.0")

    def test_build_program_script_exports_cwd_and_exec(self) -> None:
        script = build_program_script(
            program_text="python3 -q",
            bootstrap_text="echo ready",
            cwd="/srv/app",
            exports={"LLM_TTY_TELL_URL": "127.0.0.1:9999"},
        )

        self.assertIn("cd /srv/app", script)
        self.assertIn("export LLM_TTY_TELL_URL=127.0.0.1:9999", script)
        self.assertIn("echo ready", script)
        self.assertIn("exec python3 -q", script)


if __name__ == "__main__":
    unittest.main()
