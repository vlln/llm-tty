from dataclasses import dataclass

RAW_SUBMIT_MODE = "raw"
SHELL_BLOCK_SUBMIT_MODE = "shell_block"


def shell_block_command(text: str) -> str:
    body = text.rstrip("\n")
    delimiter = "__LLM_TTY_CMD__"
    while delimiter in body:
        delimiter = f"_{delimiter}_"
    return f"bash <<'{delimiter}'\n{body}\n{delimiter}"


@dataclass
class EnvironmentSpec:
    command: list[str]
    env: dict[str, str]
    display_name: str
    interactive_startup: bool = False
    interactive_foreground: bool = True
    tell_server_host: str = "127.0.0.1"
    ready_command: str | None = None
    submit_mode: str = RAW_SUBMIT_MODE

    def prepare_assistant_text(self, text: str) -> str:
        if self.submit_mode == SHELL_BLOCK_SUBMIT_MODE and "\n" in text.rstrip("\n"):
            return shell_block_command(text)
        return text
