import unittest

from llm_tty.environment import EnvironmentSpec, SHELL_BLOCK_SUBMIT_MODE, shell_block_command


class EnvironmentSpecTest(unittest.TestCase):
    def test_environment_spec_keeps_explicit_values(self) -> None:
        spec = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./bin/start-local.sh"],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "9999",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:9999",
            },
            display_name="local",
            interactive_startup=False,
            tell_server_host="127.0.0.1",
            ready_command='tell "Environment is ready. Waiting for instructions."',
            submit_mode=SHELL_BLOCK_SUBMIT_MODE,
        )

        self.assertEqual(spec.command, ["/bin/bash", "-lc", "./bin/start-local.sh"])
        self.assertEqual(
            spec.env,
            {
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "9999",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:9999",
            },
        )
        self.assertEqual(spec.display_name, "local")
        self.assertFalse(spec.interactive_startup)
        self.assertEqual(spec.tell_server_host, "127.0.0.1")
        self.assertEqual(spec.ready_command, 'tell "Environment is ready. Waiting for instructions."')
        self.assertEqual(spec.submit_mode, SHELL_BLOCK_SUBMIT_MODE)

    def test_prepare_assistant_text_wraps_multiline_shell_reply_in_block_mode(self) -> None:
        spec = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./bin/start-local.sh"],
            env={},
            display_name="local",
            submit_mode=SHELL_BLOCK_SUBMIT_MODE,
        )

        reply = "cat > /tmp/test.txt <<'EOF'\nhello\nEOF\ncat /tmp/test.txt"

        self.assertEqual(spec.prepare_assistant_text(reply), shell_block_command(reply))

    def test_prepare_assistant_text_keeps_single_line_reply_in_block_mode(self) -> None:
        spec = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./bin/start-local.sh"],
            env={},
            display_name="local",
            submit_mode=SHELL_BLOCK_SUBMIT_MODE,
        )

        self.assertEqual(spec.prepare_assistant_text("pwd"), "pwd")


if __name__ == "__main__":
    unittest.main()
