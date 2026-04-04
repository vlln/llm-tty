from __future__ import annotations

import os
import json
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

    def test_attach_swebench_instance_describe_uses_non_tell_ready_command(self) -> None:
        env = os.environ.copy()
        env["LLM_TTY_TELL_URL"] = "http://127.0.0.1:9590"
        env["LLM_TTY_LAUNCHER_MODE"] = "describe"

        result = subprocess.run(
            ["/usr/bin/bash", str(self.project_root / "swebench_harness" / "attach-swebench-instance.sh"), "demo-container"],
            check=True,
            text=True,
            capture_output=True,
            env=env,
        )

        payload = json.loads(result.stdout)
        self.assertEqual(payload["display_name"], "swebench-instance")
        self.assertEqual(payload["ready_command"], "printf 'Environment is ready. Waiting for the task.\\n'")

    def test_attach_swebench_instance_injects_escape_helper(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_docker = Path(tmpdir) / "docker"
            fake_docker.write_text(
                textwrap.dedent(
                    """\
                    #!/usr/bin/env bash
                    set -euo pipefail
                    cmd="${1:-}"
                    shift || true
                    case "$cmd" in
                      inspect)
                        printf '%s\n' "172.17.0.1"
                        ;;
                      start)
                        exit 0
                        ;;
                      cp)
                        printf '%s\n' "$cmd" "$@"
                        ;;
                      exec)
                        printf '%s\n' "$cmd" "$@"
                        ;;
                      *)
                        echo "unexpected docker subcommand: $cmd" >&2
                        exit 1
                        ;;
                    esac
                    """
                ),
                encoding="utf-8",
            )
            fake_docker.chmod(fake_docker.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

            env = os.environ.copy()
            env["PATH"] = f"{tmpdir}:{env['PATH']}"
            env["LLM_TTY_TELL_URL"] = "http://127.0.0.1:9590"

            result = subprocess.run(
                ["/usr/bin/bash", str(self.project_root / "swebench_harness" / "attach-swebench-instance.sh"), "demo-container"],
                check=True,
                text=True,
                capture_output=True,
                env=env,
            )

            self.assertIn('cp', result.stdout)
            self.assertIn('attach-swebench-helper.sh', result.stdout)
            self.assertIn('/tmp/llm-tty-bin/tell', result.stdout)
            self.assertIn('export PATH=/tmp/llm-tty-bin:$PATH', result.stdout)
            self.assertIn('export GIT_PAGER=cat', result.stdout)
            self.assertIn('export PAGER=cat', result.stdout)
            self.assertIn('export LESS=', result.stdout)
            self.assertIn('__LLM_TTY_LAUNCHER_ENV__', result.stdout)

    def test_attach_swebench_instance_keeps_original_tell_url_for_invalid_gateway(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_docker = Path(tmpdir) / "docker"
            fake_docker.write_text(
                textwrap.dedent(
                    """\
                    #!/usr/bin/env bash
                    set -euo pipefail
                    cmd="${1:-}"
                    shift || true
                    case "$cmd" in
                      inspect)
                        printf '%s\n' "invalid IP"
                        ;;
                      start)
                        exit 0
                        ;;
                      cp)
                        exit 0
                        ;;
                      exec)
                        if [[ "${1:-}" == "-it" ]]; then
                          printf '%s\n' "$@"
                        fi
                        ;;
                      *)
                        echo "unexpected docker subcommand: $cmd" >&2
                        exit 1
                        ;;
                    esac
                    """
                ),
                encoding="utf-8",
            )
            fake_docker.chmod(fake_docker.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

            env = os.environ.copy()
            env["PATH"] = f"{tmpdir}:{env['PATH']}"
            env["LLM_TTY_TELL_URL"] = "http://127.0.0.1:9590/tell"

            result = subprocess.run(
                ["/usr/bin/bash", str(self.project_root / "swebench_harness" / "attach-swebench-instance.sh"), "demo-container"],
                check=True,
                text=True,
                capture_output=True,
                env=env,
            )

            self.assertIn("export LLM_TTY_TELL_URL=http://127.0.0.1:9590/tell", result.stdout)
            self.assertNotIn("invalid\\ IP", result.stdout)

    def test_attach_swebench_instance_starts_container_before_gateway_rewrite(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_docker = Path(tmpdir) / "docker"
            started_flag = Path(tmpdir) / "started"
            fake_docker.write_text(
                textwrap.dedent(
                    f"""\
                    #!/usr/bin/env bash
                    set -euo pipefail
                    cmd="${{1:-}}"
                    shift || true
                    case "$cmd" in
                      inspect)
                        if [[ -f "{started_flag}" ]]; then
                          printf '%s\\n' "172.17.0.1"
                        fi
                        ;;
                      start)
                        : > "{started_flag}"
                        exit 0
                        ;;
                      cp)
                        exit 0
                        ;;
                      exec)
                        if [[ "${{1:-}}" == "-it" ]]; then
                          printf '%s\\n' "$@"
                        fi
                        ;;
                      *)
                        echo "unexpected docker subcommand: $cmd" >&2
                        exit 1
                        ;;
                    esac
                    """
                ),
                encoding="utf-8",
            )
            fake_docker.chmod(fake_docker.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

            env = os.environ.copy()
            env["PATH"] = f"{tmpdir}:{env['PATH']}"
            env["LLM_TTY_TELL_URL"] = "http://127.0.0.1:9590/tell"

            result = subprocess.run(
                ["/usr/bin/bash", str(self.project_root / "swebench_harness" / "attach-swebench-instance.sh"), "demo-container"],
                check=True,
                text=True,
                capture_output=True,
                env=env,
            )

            self.assertIn("export LLM_TTY_TELL_URL=http://172.17.0.1:9590/tell", result.stdout)
            self.assertIn("__LLM_TTY_LAUNCHER_ENV__", result.stdout)
            self.assertIn("http://172.17.0.1:9590/tell", result.stdout)


if __name__ == "__main__":
    unittest.main()
