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
        if self.environment.display_name == "launcher":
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
        answer = prompt.strip()
        if answer == "/exit":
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
            
            # 不截断，不解析，将 LLM 输出全量、原汁原味地打入 PTY
            if control := self._control_bytes(reply):
                self.bridge.send_bytes(control)
            else:
                self.bridge.send_text(reply)

            # 目标环境收到命令后执行，如果触碰了 Tell，环境自己就会挂起阻塞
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
            prompt = frame.boundary or self.detector.detect(frame.text)
            self.current_prompt = prompt or self.current_prompt
            
            if frame.text:
                chunks.append(frame.text)
                if frame.reason == "boundary":
                    break
                    
            if frame.reason == "eof":
                break
                
            if frame.reason == "idle":
                # 核心同步逻辑：如果带外信道处于阻塞状态，说明目标环境正在停顿等待人类
                # 我们继续轮询，不要误以为执行结束去打扰 LLM
                if self.tell_hub.is_busy():
                    continue
                if not expect_prompt or any(p.strip() for p in chunks):
                    break
                
        output = "\n".join(part for part in chunks if part.strip())
        exit_code = self.bridge.wait() if frame.reason == "eof" else None
        return TurnResult(output=output, prompt=self.current_prompt, exit_code=exit_code)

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


def create_session_runtime(
    *,
    launcher: str | None,
    project_root: Path,
    tell_hub: TellHub,
    session_store: SessionStore,
) -> SessionRuntime:
    detector = PromptDetector(HARD_BOUNDARY_PATTERNS)
    tell_server = TellServer(hub=tell_hub)
    tell_server.start()
    
    environment = resolve_environment(launcher_text=launcher, tell_port=tell_server.port, project_root=project_root)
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
