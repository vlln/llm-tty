from __future__ import annotations

import os
import stat
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path


class LauncherScriptTest(unittest.TestCase):
    project_root = Path("/home/vlln/Project/llm-tty")

    def _run_start_ssh(self, tell_url: str) -> list[str]:
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_ssh = Path(tmpdir) / "ssh"
            fake_ssh.write_text(
                textwrap.dedent(
                    """\
                    #!/usr/bin/env bash
                    set -euo pipefail
                    printf '%s\n' "$@"
                    """
                ),
                encoding="utf-8",
            )
            fake_ssh.chmod(fake_ssh.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

            env = os.environ.copy()
            env["PATH"] = f"{tmpdir}:{env['PATH']}"
            env["LLM_TTY_TELL_URL"] = tell_url
            result = subprocess.run(
                ["/usr/bin/bash", str(self.project_root / "bin" / "start-ssh.sh"), "user@example.test"],
                check=True,
                text=True,
                capture_output=True,
                env=env,
            )
            return result.stdout.splitlines()

    def test_start_ssh_adds_reverse_tunnel_for_loopback_tell_url(self) -> None:
        args = self._run_start_ssh("http://127.0.0.1:9590")

        self.assertEqual(args[:5], ["-tt", "-o", "ExitOnForwardFailure=yes", "-R", "127.0.0.1:9590:127.0.0.1:9590"])
        self.assertEqual(args[5], "user@example.test")
        self.assertIn("export LLM_TTY_TELL_URL=http://127.0.0.1:9590", args[6])

    def test_start_ssh_keeps_non_loopback_tell_url_without_reverse_tunnel(self) -> None:
        args = self._run_start_ssh("http://example.test:9590/tell")

        self.assertEqual(args[:2], ["-tt", "user@example.test"])
        self.assertNotIn("-R", args)
        self.assertIn("export LLM_TTY_TELL_URL=http://example.test:9590/tell", args[2])


if __name__ == "__main__":
    unittest.main()
