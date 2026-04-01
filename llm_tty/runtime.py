from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from .boundary_detectors import HARD_BOUNDARY_PATTERNS, PromptDetector
from .context import ContextManager
from .environment import EnvironmentSpec
from .llm_client import LLMClient, LLMError
from .pty_bridge import PTYBridge
from .session_store import SessionStore


@dataclass
class TurnResult:
    output: str
    prompt: str
    exit_code: int | None


@dataclass
class SessionRuntime:
    project_root: Path
    session_store: SessionStore
    detector: PromptDetector
    environment: EnvironmentSpec
    client: LLMClient
    context: ContextManager
    bridge: PTYBridge
    current_prompt: str = ""
    requested_exit_code: int | None = None
    _pending_turn_inputs: list[str] | None = None

    def complete_startup(self) -> int | None:
        if self.environment.interactive_startup:
            frame = self.bridge.handoff_stdio_until_boundary(self.detector.detect)
        else:
            frame = self.bridge.read_frame(boundary_checker=self.detector.detect)

        self.bridge.set_event_writer(self._record_bridge_event)
        if not self.environment.interactive_startup and frame.raw_text:
            self._record_bridge_event("tty.output", {"raw_text": frame.raw_text})
        self.current_prompt = frame.boundary or self.detector.detect(frame.text)
        
        return self._finish(self.bridge.wait()) if frame.reason == "eof" else None

    def run(self, prompt: str, *, use_ready_command: bool = True) -> int:
        try:
            return self._run_loop(prompt, use_ready_command=use_ready_command)
        except RuntimeError as exc:
            self.session_store.append_event("runtime.error", {"text": str(exc)})
            return self._finish(1, error=str(exc))
        finally:
            self.close()

    def close(self) -> None:
        self.bridge.terminate()
        self.bridge.close()

    def request_stop(self, exit_code: int = 0) -> None:
        self.requested_exit_code = exit_code
        self.bridge.terminate()

    def _record_bridge_event(self, event_type: str, data: dict[str, object]) -> None:
        self.session_store.append_event(event_type, data)
        if event_type == "tty.input" and isinstance(data.get("raw_text"), str):
            if self._pending_turn_inputs is None:
                self._pending_turn_inputs = []
            self._pending_turn_inputs.append(str(data["raw_text"]))

    def _run_loop(self, prompt: str, *, use_ready_command: bool) -> int:
        if (answer := prompt.strip()) == "/exit":
            return self._finish(0)

        if answer:
            self.context.append("user", f"{answer}\n{self.current_prompt}" if self.current_prompt else answer)
        elif use_ready_command and self.environment.ready_command is not None:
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
        context_output = self._strip_pending_input_echo(turn.output)
        if context_output.strip():
            self.context.append("user", context_output)
        self._pending_turn_inputs = []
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
            if frame.reason == "idle" and (not expect_prompt or any(p.strip() for p in chunks)):
                break
                
        return TurnResult(
            output="\n".join(part for part in chunks if part.strip()),
            prompt=self.current_prompt,
            exit_code=(
                self.requested_exit_code
                if frame.reason == "eof" and self.requested_exit_code is not None
                else (self.bridge.wait() if frame.reason == "eof" else None)
            ),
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

    def _strip_pending_input_echo(self, output: str) -> str:
        if not output or not self._pending_turn_inputs:
            return output
        expected = "".join(
            part.replace("\r\n", "\n").replace("\r", "\n")
            for part in self._pending_turn_inputs
        )
        if not output.startswith(expected):
            return output
        remainder = output[len(expected):]
        if remainder.startswith("\n"):
            remainder = remainder[1:]
        return remainder

def create_session_runtime(
    *,
    environment: EnvironmentSpec,
    project_root: Path,
    session_store: SessionStore,
    control_socket_path: str,
    system_prompt_path: Path | None = None,
    compact_prompt_path: Path | None = None,
    initial_messages: list[dict[str, str]] | None = None,
    initial_messages_persisted: bool = False,
) -> SessionRuntime:
    detector = PromptDetector(HARD_BOUNDARY_PATTERNS)
    session_store.append_event("session.started", {"command": environment.command, "environment": environment.display_name})

    system_prompt_file = system_prompt_path or (project_root / "SYSTEM.md")
    compact_prompt_file = compact_prompt_path or (project_root / "COMPACT.md")
    system_prompt = system_prompt_file.read_text(encoding="utf-8").strip()
    compact_prompt = compact_prompt_file.read_text(encoding="utf-8").strip()

    client = LLMClient()
    context = ContextManager(
        summarize_fn=lambda msgs: client.complete([{"role": "system", "content": compact_prompt}, *msgs]),
        session_store=session_store,
        initial_messages=(initial_messages or [{"role": "system", "content": system_prompt}]),
        initial_messages_persisted=initial_messages_persisted,
    )

    bridge = PTYBridge(command=environment.command, env=environment.env, control_socket_path=control_socket_path)
    bridge.start()
    
    return SessionRuntime(
        project_root=project_root, session_store=session_store,
        detector=detector, environment=environment,
        client=client, context=context, bridge=bridge,
    )
