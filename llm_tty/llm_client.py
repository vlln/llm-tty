from __future__ import annotations

import json
import os
import socket
from pathlib import Path
from datetime import datetime, timezone
from urllib import error, request

DEFAULT_BASE_URL = "https://api.openai.com/v1"

class LLMError(RuntimeError):
    pass


def _snippet(text: str, limit: int = 400) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[:limit] + "..."

class LLMClient:
    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        timeout: float = 120.0,
        artifact_dir: Path | None = None,
    ) -> None:
        self.api_key = api_key or os.environ.get("LLM_API_KEY")
        self.model = model or os.environ.get("LLM_MODEL")
        self.base_url = (base_url or os.environ.get("LLM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout
        self.artifact_dir = artifact_dir

        if not self.api_key:
            raise LLMError("LLM_API_KEY is required")
        if not self.model:
            raise LLMError("LLM_MODEL is required")

    def complete(self, messages: list[dict[str, str]]) -> str:
        req = request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps({"model": self.model, "messages": messages, "temperature": 0}).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            method="POST",
        )

        try:
            with request.urlopen(req, timeout=self.timeout) as response:
                raw_body = response.read().decode("utf-8", errors="replace")
                status = getattr(response, "status", None)
                content_type = response.headers.get("Content-Type", "")
            if not raw_body.strip():
                raise LLMError(
                    f"chat completion failed: empty response body"
                    + (f" (status={status})" if status is not None else "")
                )
            try:
                body = json.loads(raw_body)
            except json.JSONDecodeError as exc:
                artifact_path = self._write_response_artifact(
                    "non_json_response",
                    raw_body,
                    {"status": status, "content_type": content_type},
                )
                raise LLMError(
                    "chat completion failed: non-JSON response"
                    + (f" (status={status})" if status is not None else "")
                    + (f", content-type={content_type!r}" if content_type else "")
                    + f", body={_snippet(raw_body)!r}"
                    + (f", artifact={artifact_path}" if artifact_path is not None else "")
                ) from exc
            choice = body["choices"][0]
            message = choice["message"]
            content = message["content"]
            if content is None:
                artifact_path = self._write_response_artifact(
                    "empty_assistant_content",
                    raw_body,
                    {"status": status, "content_type": content_type},
                )
                raise LLMError(
                    "empty assistant content"
                    + f", body={_snippet(raw_body)!r}"
                    + (f", artifact={artifact_path}" if artifact_path is not None else "")
                )
            return content.strip()
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            artifact_path = self._write_response_artifact(
                "http_error_response",
                detail,
                {"status": exc.code},
            )
            raise LLMError(
                f"chat completion failed: {exc.code} {_snippet(detail)!r}"
                + (f", artifact={artifact_path}" if artifact_path is not None else "")
            ) from exc
        except error.URLError as exc:
            raise LLMError(f"chat completion failed: {exc.reason}") from exc
        except (TimeoutError, socket.timeout) as exc:
            raise LLMError("chat completion failed: timed out") from exc
        except KeyError as exc:
            artifact_path = self._write_response_artifact(
                "empty_assistant_content" if exc.args and exc.args[0] == "content" else "unexpected_response_payload",
                raw_body,
                {"status": status, "content_type": content_type},
            )
            if exc.args and exc.args[0] == "content":
                raise LLMError(
                    "empty assistant content"
                    + (f", body={_snippet(raw_body)!r}" if raw_body else "")
                    + (f", artifact={artifact_path}" if artifact_path is not None else "")
                ) from exc
            raise LLMError(
                "unexpected response payload"
                + (f", body={_snippet(raw_body)!r}" if raw_body else "")
                + (f", artifact={artifact_path}" if artifact_path is not None else "")
            ) from exc
        except (IndexError, TypeError) as exc:
            artifact_path = self._write_response_artifact(
                "unexpected_response_payload",
                raw_body,
                {"status": status, "content_type": content_type},
            )
            raise LLMError(
                "unexpected response payload"
                + (f", body={_snippet(raw_body)!r}" if raw_body else "")
                + (f", artifact={artifact_path}" if artifact_path is not None else "")
            ) from exc

    def _write_response_artifact(
        self,
        kind: str,
        raw_body: str,
        metadata: dict[str, object],
    ) -> str | None:
        if self.artifact_dir is None:
            return None
        self.artifact_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        path = self.artifact_dir / f"{timestamp}_{kind}.json"
        payload = {
            "kind": kind,
            "ts": datetime.now(timezone.utc).isoformat(),
            "base_url": self.base_url,
            "model": self.model,
            "metadata": metadata,
            "body": raw_body,
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(path)
