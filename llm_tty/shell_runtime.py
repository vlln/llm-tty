from __future__ import annotations

import os
import tempfile
import textwrap


def build_shell_runtime_rcfile(control_fd: int) -> str:
    fd, path = tempfile.mkstemp(prefix="llm-tty-bash-", suffix=".rc")
    script = textwrap.dedent(
        f"""\
        export LLM_TTY_CONTROL_FD={control_fd}

        if [ -f "$HOME/.bashrc" ]; then
          . "$HOME/.bashrc"
        fi

        tell() {{
          local message="$*"
          printf 'TELL\\t%s\\n' "$message" >&${{LLM_TTY_CONTROL_FD}}
        }}
        """
    )
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(script)
    return path
