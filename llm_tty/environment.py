from dataclasses import dataclass


@dataclass
class EnvironmentSpec:
    command: list[str]
    env: dict[str, str]
    display_name: str
    prompt_text: str
    interactive_startup: bool = False
    tell_server_host: str = "127.0.0.1"
    ready_command: str | None = None
