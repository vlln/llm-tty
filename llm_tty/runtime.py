from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path

from .boundary_detectors import HARD_BOUNDARY_PATTERNS, PromptDetector
from .context import ContextManager
from .environment import EnvironmentSpec
from .llm_client import LLMClient, LLMError
from .pty_bridge import PTYBridge
from .session_store import SessionStore
from .tell_server import TellHub, TellServer


@dataclass
class TurnResult:
    output: str
    prompt: str
    exit_code: int | None


ENVIRONMENT_PROMPT_TEXT = (
    "当前执行环境由启动脚本建立。llm-tty 核心只提供一条稳定的带外信道坐标："
    "LLM_TTY_TELL_HOST 与 LLM_TTY_TELL_PORT。\n"
    "如果你需要交还控制权、确认目标或等待人类回复，请使用当前环境原生提供的方式触发这条信道。"
    "具体命令、协议、阻塞语义与返回内容都由该环境自行定义，而不是由 llm-tty 核心规定。"
)


@dataclass
class SessionRuntime:
    project_root: Path
    tell_hub: TellHub
    session_store: SessionStore
    detector: PromptDetector
    tell_server: TellServer
    environment: EnvironmentSpec
    client: LLMClient
    context: ContextManager
    bridge: PTYBridge
    current_prompt: str = ""

    def complete_startup(self) -> int | None:
        if self.environment.interactive_startup:
            frame = self.bridge.handoff_stdio_until_boundary(self.detector.detect)
        else:
            frame = self.bridge.read_frame(boundary_checker=self.detector.detect)
            
        self.bridge.set_event_writer(self.session_store.append_event)
        self.current_prompt = frame.boundary or self.detector.detect(frame.text)
        
        return self._finish(self.bridge.wait()) if frame.reason == "eof" else None

    def run(self, prompt: str) -> int:
        try:
            return self._run_loop(prompt)
        except RuntimeError as exc:
            self.session_store.append_event("runtime.error", {"text": str(exc)})
            return self._finish(1, error=str(exc))
        finally:
            self.close()

    def close(self) -> None:
        self.bridge.terminate()
        self.bridge.close()
        self.tell_server.close()

    def _run_loop(self, prompt: str) -> int:
        if (answer := prompt.strip()) == "/exit":
            return self._finish(0)

        if answer:
            self.context.append("user", f"{answer}\n{self.current_prompt}" if self.current_prompt else answer)
        elif self.environment.ready_command is not None:
            self.context.append("assistant", self.environment.ready_command)
            self.bridge.send_text(self.environment.ready_command)
            if (exit_code := self._process_turn(expect_prompt=True)) is not None:
                return exit_code

        while True:
            reply = self._get_llm_reply()
            self.context.append("assistant", reply)
            
            if control := self._control_bytes(reply):
                self.bridge.send_bytes(control)
            else:
                self.bridge.send_text(reply)

            if (exit_code := self._process_turn(expect_prompt=True)) is not None:
                return exit_code

    def _process_turn(self, expect_prompt: bool) -> int | None:
        turn = self._read_turn(expect_prompt)
        self.current_prompt = turn.prompt
        if turn.output.strip():
            self.context.append("user", turn.output)
        return self._finish(turn.exit_code) if turn.exit_code is not None else None

    def _read_turn(self, expect_prompt: bool) -> TurnResult:
        chunks: list[str] = []
        while True:
            frame = self.bridge.read_frame(boundary_checker=self.detector.detect)
            self.current_prompt = frame.boundary or self.detector.detect(frame.text) or self.current_prompt
            
            if frame.text:
                chunks.append(frame.text)
                if frame.reason == "boundary":
                    break
            if frame.reason == "eof":
                break
            if frame.reason == "idle":
                if self.tell_hub.is_busy():
                    continue
                if not expect_prompt or any(p.strip() for p in chunks):
                    break
                
        return TurnResult(
            output="\n".join(part for part in chunks if part.strip()),
            prompt=self.current_prompt,
            exit_code=self.bridge.wait() if frame.reason == "eof" else None
        )

    def _get_llm_reply(self) -> str:
        self.context.compact_if_needed()
        last_error: Exception | None = None
        for _ in range(3):
            try:
                if reply := self.client.complete(self.context.messages()).strip():
                    return reply
                last_error = RuntimeError("LLM returned an empty reply")
            except LLMError as exc:
                last_error = exc
            time.sleep(1)
        raise RuntimeError(f"LLM request failed after retries: {last_error}")

    def _finish(self, exit_code: int, error: str | None = None) -> int:
        data: dict[str, object] = {"exit_code": exit_code}
        if error is not None:
            data["error"] = error
        self.session_store.append_event("session.ended", data)
        return exit_code

    @staticmethod
    def _control_bytes(reply: str) -> bytes | None:
        normalized = reply.strip().upper().replace(" ", "").replace("-", "")
        return {"CTRLC": b"\x03", "^C": b"\x03", "CTRLD": b"\x04", "^D": b"\x04", "CTRLZ": b"\x1a", "^Z": b"\x1a"}.get(normalized)


def _build_environment(
    *,
    launcher: str,
    display_name: str,
    interactive_startup: bool,
    tell_port: int,
) -> EnvironmentSpec:
    default_shell = os.environ.get("SHELL", "/bin/bash")
    return EnvironmentSpec(
        command=[default_shell, "-lc", launcher.strip()],
        env={
            "LLM_TTY_TELL_HOST": "127.0.0.1",
            "LLM_TTY_TELL_PORT": str(tell_port),
        },
        display_name=display_name,
        prompt_text=ENVIRONMENT_PROMPT_TEXT,
        interactive_startup=interactive_startup,
        tell_server_host="0.0.0.0" if interactive_startup else "127.0.0.1",
        ready_command=None,
    )


def create_session_runtime(
    *,
    launcher: str,
    display_name: str,
    interactive_startup: bool,
    project_root: Path,
    tell_hub: TellHub,
    session_store: SessionStore,
) -> SessionRuntime:
    detector = PromptDetector(HARD_BOUNDARY_PATTERNS)
    tell_server = TellServer(hub=tell_hub)
    tell_server.start()
    
    environment = _build_environment(
        launcher=launcher,
        display_name=display_name,
        interactive_startup=interactive_startup,
        tell_port=tell_server.port,
    )
    if environment.tell_server_host != tell_server.host:
        tell_server.close()
        tell_server = TellServer(hub=tell_hub, port=tell_server.port, host=environment.tell_server_host)
        tell_server.start()
        
    session_store.append_event("session.started", {"command": environment.command, "environment": environment.display_name})
    
    system_prompt = "\n\n".join([
        (project_root / "SYSTEM.md").read_text(encoding="utf-8").strip(),
        environment.prompt_text
    ])
    compact_prompt = (project_root / "COMPACT.md").read_text(encoding="utf-8").strip()
    
    client = LLMClient()
    context = ContextManager(
        summarize_fn=lambda msgs: client.complete([{"role": "system", "content": compact_prompt}, *msgs]),
        session_store=session_store,
        initial_messages=[{"role": "system", "content": system_prompt}],
    )

    bridge = PTYBridge(command=environment.command, env=environment.env)
    bridge.start()
    
    return SessionRuntime(
        project_root=project_root, tell_hub=tell_hub, session_store=session_store,
        detector=detector, tell_server=tell_server, environment=environment,
        client=client, context=context, bridge=bridge,
    )
