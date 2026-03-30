import os
import unittest

from llm_tty.environment import format_ssh_command_template, resolve_environment


class EnvironmentResolutionTest(unittest.TestCase):
    def test_local_default_shell_sets_tell_env_and_ready_command(self) -> None:
        default_shell = os.environ.get("SHELL", "/bin/bash")
        spec = resolve_environment(
            env_name="local",
            program_text=None,
            bootstrap_text=None,
            docker_container=None,
            docker_tell_host=None,
            ssh_host=None,
            ssh_launcher=None,
            ssh_control_path=None,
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
            env_name="local",
            program_text="python3 -q",
            bootstrap_text="echo ready",
            docker_container=None,
            docker_tell_host=None,
            ssh_host=None,
            ssh_launcher=None,
            ssh_control_path=None,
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

    def test_docker_requires_container(self) -> None:
        with self.assertRaisesRegex(ValueError, "docker-container"):
            resolve_environment(
            env_name="docker",
            program_text=None,
            bootstrap_text=None,
            docker_container=None,
            docker_tell_host=None,
            ssh_host=None,
            ssh_launcher=None,
            ssh_control_path=None,
            cwd=None,
            tell_port=9999,
            )

    def test_docker_uses_container_reachable_tell_host(self) -> None:
        spec = resolve_environment(
            env_name="docker",
            program_text="python3 -q",
            bootstrap_text="echo ready",
            docker_container="devbox",
            docker_tell_host="172.17.0.1",
            ssh_host=None,
            ssh_launcher=None,
            ssh_control_path=None,
            cwd="/srv/app",
            tell_port=9999,
        )

        self.assertEqual(spec.command[:5], ["docker", "exec", "-it", "devbox", "/bin/bash"])
        self.assertEqual(spec.escape_name, "tell")
        self.assertEqual(spec.tell_server_host, "0.0.0.0")
        self.assertIn("export LLM_TTY_TELL_URL=172.17.0.1:9999", spec.command[-1])

    def test_ssh_builds_remote_shell_wrapper_and_reverse_tunnel(self) -> None:
        spec = resolve_environment(
            env_name="ssh",
            program_text="python3 -q",
            bootstrap_text="echo ready",
            docker_container=None,
            docker_tell_host=None,
            ssh_host="devbox",
            ssh_launcher=None,
            ssh_control_path="/tmp/test.sock",
            cwd="/srv/app",
            tell_port=9999,
            ssh_tell_port=19999,
        )

        self.assertEqual(spec.command[:7], ["ssh", "-tt", "-o", "ControlPath=/tmp/test.sock", "-R", "19999:127.0.0.1:9999", "devbox"])
        self.assertIn("/bin/bash -lc", spec.command[-1])
        self.assertIn("cd /srv/app", spec.command[-1])
        self.assertIn("export LLM_TTY_TELL_URL=127.0.0.1:19999", spec.command[-1])
        self.assertIn("echo ready", spec.command[-1])
        self.assertIn("exec python3 -q", spec.command[-1])

    def test_ssh_launcher_allows_custom_auth_wrapper(self) -> None:
        spec = resolve_environment(
            env_name="ssh",
            program_text=None,
            bootstrap_text=None,
            docker_container=None,
            docker_tell_host=None,
            ssh_host="user@example.com",
            ssh_launcher="sshpass -p secret ssh -tt -R {remote_tell_port}:127.0.0.1:{local_tell_port} {host} {remote_command}",
            ssh_control_path="/tmp/test.sock",
            cwd=None,
            tell_port=9999,
            ssh_tell_port=19999,
        )

        self.assertEqual(spec.command[:3], ["sshpass", "-p", "secret"])
        self.assertIn("user@example.com", spec.command)
        self.assertIn("19999:127.0.0.1:9999", spec.command)
        self.assertIn("/bin/bash -lc", " ".join(spec.command))

    def test_format_ssh_command_template_supports_control_path(self) -> None:
        command = format_ssh_command_template(
            "ssh -M -S {control_path} {host}",
            host="user@example.com",
            remote_command="",
            local_tell_port=0,
            remote_tell_port=0,
            control_path="/tmp/test.sock",
        )

        self.assertEqual(command, ["ssh", "-M", "-S", "/tmp/test.sock", "user@example.com"])


if __name__ == "__main__":
    unittest.main()
