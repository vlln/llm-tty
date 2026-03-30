import os
import unittest

from llm_tty.environment import resolve_environment


class EnvironmentResolutionTest(unittest.TestCase):
    def test_local_default_shell_sets_tell_env_and_ready_command(self) -> None:
        default_shell = os.environ.get("SHELL", "/bin/bash")
        spec = resolve_environment(
            env_name="local",
            program_text=None,
            bootstrap_text=None,
            docker_container=None,
            ssh_host=None,
            cwd="/tmp/demo",
            tell_url="127.0.0.1:9999",
        )

        self.assertEqual(spec.command, [default_shell, "-i"])
        self.assertEqual(spec.env["LLM_TTY_TELL_URL"], "127.0.0.1:9999")
        self.assertEqual(spec.cwd, "/tmp/demo")
        self.assertIn("curl -X POST 127.0.0.1:9999", spec.ready_command)

    def test_local_bootstrap_wraps_program_in_shell_script(self) -> None:
        default_shell = os.environ.get("SHELL", "/bin/bash")
        spec = resolve_environment(
            env_name="local",
            program_text="python3 -q",
            bootstrap_text="echo ready",
            docker_container=None,
            ssh_host=None,
            cwd="/tmp/demo",
            tell_url="127.0.0.1:9999",
        )

        self.assertEqual(spec.command[:2], [default_shell, "-lc"])
        self.assertIn("cd /tmp/demo", spec.command[2])
        self.assertIn("export LLM_TTY_TELL_URL=127.0.0.1:9999", spec.command[2])
        self.assertIn("echo ready", spec.command[2])
        self.assertIn("exec python3 -q", spec.command[2])
        self.assertEqual(spec.env, {})
        self.assertIsNone(spec.cwd)

    def test_docker_requires_container(self) -> None:
        with self.assertRaisesRegex(ValueError, "docker-container"):
            resolve_environment(
                env_name="docker",
                program_text=None,
                bootstrap_text=None,
                docker_container=None,
                ssh_host=None,
                cwd=None,
                tell_url="127.0.0.1:9999",
            )

    def test_ssh_builds_remote_shell_wrapper(self) -> None:
        spec = resolve_environment(
            env_name="ssh",
            program_text="python3 -q",
            bootstrap_text="echo ready",
            docker_container=None,
            ssh_host="devbox",
            cwd="/srv/app",
            tell_url="127.0.0.1:9999",
        )

        self.assertEqual(spec.command[:4], ["ssh", "-tt", "devbox", "/bin/bash"])
        self.assertIn("cd /srv/app", spec.command[-1])
        self.assertIn("echo ready", spec.command[-1])
        self.assertIn("exec python3 -q", spec.command[-1])


if __name__ == "__main__":
    unittest.main()
