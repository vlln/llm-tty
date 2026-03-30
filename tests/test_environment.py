import os
import unittest
from pathlib import Path

from llm_tty.environment import resolve_environment


class EnvironmentResolutionTest(unittest.TestCase):
    def test_local_environment_uses_explicit_launcher_path(self) -> None:
        default_shell = os.environ.get("SHELL", "/bin/bash")
        project_root = Path("/home/vlln/Project/llm-tty")
        spec = resolve_environment(
            launcher_text=str(project_root / "bin" / "start-local.sh"),
            display_name="local",
            interactive_startup=False,
            tell_port=9999,
        )

        self.assertEqual(spec.command, [default_shell, "-lc", str(project_root / "bin" / "start-local.sh")])
        self.assertEqual(spec.env, {"LLM_TTY_TELL_HOST": "127.0.0.1", "LLM_TTY_TELL_PORT": "9999"})
        self.assertEqual(spec.tell_server_host, "127.0.0.1")
        self.assertEqual(spec.display_name, "local")
        self.assertFalse(spec.interactive_startup)
        self.assertIsNone(spec.ready_command)

    def test_launcher_environment_uses_public_channel_coordinates(self) -> None:
        spec = resolve_environment(
            launcher_text="./scripts/start-remote-env.sh",
            display_name="launcher",
            interactive_startup=True,
            tell_port=9999,
        )

        self.assertEqual(spec.command, [os.environ.get("SHELL", "/bin/bash"), "-lc", "./scripts/start-remote-env.sh"])
        self.assertEqual(spec.env, {"LLM_TTY_TELL_HOST": "127.0.0.1", "LLM_TTY_TELL_PORT": "9999"})
        self.assertEqual(spec.tell_server_host, "0.0.0.0")
        self.assertEqual(spec.display_name, "launcher")
        self.assertTrue(spec.interactive_startup)

    def test_prompt_text_keeps_protocol_definition_in_environment(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        spec = resolve_environment(
            launcher_text=str(project_root / "bin" / "start-local.sh"),
            display_name="local",
            interactive_startup=False,
            tell_port=9999,
        )

        self.assertIn("LLM_TTY_TELL_HOST", spec.prompt_text)
        self.assertIn("LLM_TTY_TELL_PORT", spec.prompt_text)
        self.assertNotIn("curl", spec.prompt_text)
        self.assertNotIn("tell=", spec.prompt_text)


if __name__ == "__main__":
    unittest.main()
