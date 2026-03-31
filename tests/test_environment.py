import unittest

from llm_tty.environment import EnvironmentSpec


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
            prompt_text="prompt text",
            interactive_startup=False,
            tell_server_host="127.0.0.1",
            ready_command='tell "Environment is ready. Waiting for instructions."',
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
        self.assertEqual(spec.prompt_text, "prompt text")
        self.assertFalse(spec.interactive_startup)
        self.assertEqual(spec.tell_server_host, "127.0.0.1")
        self.assertEqual(spec.ready_command, 'tell "Environment is ready. Waiting for instructions."')


if __name__ == "__main__":
    unittest.main()
