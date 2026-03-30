from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from .boundary_detectors import HARD_BOUNDARY_PATTERNS, PromptDetector
from .context import ContextManager
from .environment import EnvironmentSpec, resolve_environment
from .llm_client import LLMClient, LLMError
from .pty_bridge import PTYBridge
from .session_store import SessionStore
from .tell_server import TellHub, TellServer


@dataclass
class TurnResult:
    output: str
    prompt: str
    exit_code: int | None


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
        startup_frame = self._startup_frame()
        self.current_prompt = startup_frame.boundary or self.detector.detect(startup_frame.text)
        if startup_frame.reason == "eof":
            return finish_session(self.session_store, self.bridge.wait())
        return None

    def run(self, prompt: str) -> int:
        try:
            answer = prompt.strip()
            if answer:
                if answer == "/exit":
                    return finish_session(self.session_store, 0)
                self.context.append("user", f"{answer}\n{self.current_prompt}" if self.current_prompt else answer)
            elif self.environment.ready_command is not None:
                self.context.append("assistant", self.environment.ready_command)
                self.bridge.send_text(self.environment.ready_command)
                turn = read_turn(self.bridge, self.detector, self.current_prompt, expect_prompt=True)
                self.current_prompt = turn.prompt
                if turn.output.strip():
                    self.context.append("user", turn.output)
                if turn.exit_code is not None:
                    return finish_session(self.session_store, turn.exit_code)

            while True:
                try:
                    reply = complete(self.client, self.context)
                except RuntimeError as exc:
                    self.session_store.append_event("runtime.error", {"text": str(exc)})
                    return finish_session(self.session_store, 1, error=str(exc))

                effective_reply, escape_wait = truncate_after_escape(reply, self.environment.escape_marker)
                self.context.append("assistant", effective_reply)
                control = control_bytes(effective_reply)

                if control is not None:
                    self.bridge.send_bytes(control)
                    wait_for_prompt = True
                else:
                    self.bridge.send_text(effective_reply)
                    wait_for_prompt = escape_wait

                turn = read_turn(self.bridge, self.detector, self.current_prompt, expect_prompt=wait_for_prompt)
                self.current_prompt = turn.prompt
                if turn.output.strip():
                    self.context.append("user", turn.output)
                if turn.exit_code is not None:
                    return finish_session(self.session_store, turn.exit_code)
        finally:
            self.close()

    def close(self) -> None:
        self.bridge.terminate()
        self.bridge.close()
        self.tell_server.close()

    def _startup_frame(self) -> Frame:
        if self.environment.display_name == "launcher":
            frame = self.bridge.handoff_stdio_until_boundary(self.detector.detect)
            self.bridge.set_event_writer(self.session_store.append_event)
            return frame

        self.bridge.set_event_writer(self.session_store.append_event)
        return self.bridge.read_frame(boundary_checker=self.detector.detect)


def read_turn(
    bridge: PTYBridge,
    detector: PromptDetector,
    current_prompt: str,
    expect_prompt: bool = False,
) -> TurnResult:
    chunks: list[str] = []
    while True:
        frame = bridge.read_frame(boundary_checker=detector.detect)
        prompt = frame.boundary or detector.detect(frame.text)
        current_prompt = prompt or current_prompt
        
        if frame.text:
            chunks.append(frame.text)
            if frame.reason == "boundary":
                break
                
        if frame.reason == "eof":
            output = "\n".join(part for part in chunks if part.strip())
            return TurnResult(output=output, prompt=current_prompt, exit_code=bridge.wait())
            
        if frame.reason == "idle":
            if expect_prompt and not any(part.strip() for part in chunks):
                continue
            break
            
    output = "\n".join(part for part in chunks if part.strip())
    return TurnResult(output=output, prompt=current_prompt, exit_code=None)


def run_session(
    prompt: str,
    launcher: str | None,
    program: str | None,
    bootstrap: str | None,
    cwd: str | None,
    project_root: Path,
    tell_hub: TellHub,
    session_store: SessionStore,
) -> int:
    runtime = create_session_runtime(
        launcher=launcher,
        program=program,
        bootstrap=bootstrap,
        cwd=cwd,
        project_root=project_root,
        tell_hub=tell_hub,
        session_store=session_store,
    )
    startup_exit_code = runtime.complete_startup()
    if startup_exit_code is not None:
        runtime.close()
        return startup_exit_code
    return runtime.run(prompt)


def create_session_runtime(
    *,
    launcher: str | None,
    program: str | None,
    bootstrap: str | None,
    cwd: str | None,
    project_root: Path,
    tell_hub: TellHub,
    session_store: SessionStore,
) -> SessionRuntime:
    detector = PromptDetector(HARD_BOUNDARY_PATTERNS)
    tell_server = TellServer(hub=tell_hub)
    tell_server.start()
    environment = resolve_environment(
        launcher_text=launcher,
        program_text=program,
        bootstrap_text=bootstrap,
        cwd=cwd,
        tell_port=tell_server.port,
        project_root=project_root,
    )
    if environment.tell_server_host != tell_server.host:
        tell_server.close()
        tell_server = TellServer(hub=tell_hub, port=tell_server.port, host=environment.tell_server_host)
        tell_server.start()
    session_store.append_event(
        "session.started",
        {"command": environment.command, "environment": environment.display_name},
    )
    
    system_prompt = (project_root / "SYSTEM.md").read_text(encoding="utf-8").strip()
    system_prompt = "\n\n".join([system_prompt, environment.prompt_text])
    compact_prompt = (project_root / "COMPACT.md").read_text(encoding="utf-8").strip()
    
    client = LLMClient()
    context = ContextManager(
        summarize_fn=lambda msgs: client.complete([{"role": "system", "content": compact_prompt}, *msgs]),
        session_store=session_store,
        initial_messages=[{"role": "system", "content": system_prompt}],
    )

    bridge = PTYBridge(
        command=environment.command,
        env=environment.env,
        cwd=environment.cwd,
        event_writer=None,
    )
    bridge.start()
    return SessionRuntime(
        project_root=project_root,
        tell_hub=tell_hub,
        session_store=session_store,
        detector=detector,
        tell_server=tell_server,
        environment=environment,
        client=client,
        context=context,
        bridge=bridge,
    )


def complete(client: LLMClient, context: ContextManager) -> str:
    context.compact_if_needed()
    last_error: Exception | None = None
    for _ in range(3):
        try:
            reply = client.complete(context.messages()).strip()
            if reply:
                return reply
            last_error = RuntimeError("LLM returned an empty reply")
            time.sleep(1)
        except LLMError as exc:
            last_error = exc
            time.sleep(1)
    raise RuntimeError(f"LLM request failed after retries: {last_error}")


def finish_session(session_store: SessionStore, exit_code: int, error: str | None = None) -> int:
    data: dict[str, object] = {"exit_code": exit_code}
    if error is not None:
        data["error"] = error
    session_store.append_event("session.ended", data)
    return exit_code


def control_bytes(reply: str) -> bytes | None:
    normalized = reply.strip().upper().replace(" ", "").replace("-", "")
    if normalized in {"CTRLC", "^C"}:
        return b"\x03"
    if normalized in {"CTRLD", "^D"}:
        return b"\x04"
    if normalized in {"CTRLZ", "^Z"}:
        return b"\x1a"
    return None


def truncate_after_escape(reply: str, escape_marker: str) -> tuple[str, bool]:
    lines = reply.splitlines()
    if not lines:
        return reply, False
    kept: list[str] = []
    for line in lines:
        kept.append(line)
        if is_escape_line(line, escape_marker):
            return "\n".join(kept), True
    return reply, False


def is_escape_line(line: str, escape_marker: str) -> bool:
    stripped = line.strip()
    return bool(stripped) and ("LLM_TTY_TELL_URL" in stripped or escape_marker in stripped)
