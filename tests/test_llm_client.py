import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from llm_tty.llm_client import LLMClient, LLMError


class LLMClientTest(unittest.TestCase):
    def test_complete_wraps_timeout_error_as_llm_error(self) -> None:
        client = LLMClient(api_key="test-key", model="test-model", base_url="http://example.test")

        with patch("llm_tty.llm_client.request.urlopen", side_effect=TimeoutError):
            with self.assertRaisesRegex(LLMError, "timed out"):
                client.complete([{"role": "user", "content": "hello"}])

    def test_complete_wraps_socket_timeout_as_llm_error(self) -> None:
        client = LLMClient(api_key="test-key", model="test-model", base_url="http://example.test")

        with patch("llm_tty.llm_client.request.urlopen", side_effect=socket.timeout):
            with self.assertRaisesRegex(LLMError, "timed out"):
                client.complete([{"role": "user", "content": "hello"}])

    def test_complete_records_artifact_for_unexpected_response_payload(self) -> None:
        class FakeResponse:
            status = 200

            def __init__(self) -> None:
                self.headers = {"Content-Type": "application/json"}

            def read(self) -> bytes:
                return b'{"choices":[{}]}'

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb) -> None:
                return None

        with tempfile.TemporaryDirectory() as tmpdir:
            client = LLMClient(
                api_key="test-key",
                model="test-model",
                base_url="http://example.test",
                artifact_dir=Path(tmpdir),
            )

            with patch("llm_tty.llm_client.request.urlopen", return_value=FakeResponse()):
                with self.assertRaisesRegex(LLMError, "unexpected response payload"):
                    client.complete([{"role": "user", "content": "hello"}])

            artifacts = list(Path(tmpdir).glob("*_unexpected_response_payload.json"))
            self.assertEqual(len(artifacts), 1)
            payload = artifacts[0].read_text(encoding="utf-8")
            self.assertIn('"body": "{\\"choices\\":[{}]}"', payload)

    def test_complete_records_artifact_for_empty_assistant_content(self) -> None:
        class FakeResponse:
            status = 200

            def __init__(self) -> None:
                self.headers = {"Content-Type": "application/json"}

            def read(self) -> bytes:
                return b'{"choices":[{"message":{"role":"assistant"}}]}'

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb) -> None:
                return None

        with tempfile.TemporaryDirectory() as tmpdir:
            client = LLMClient(
                api_key="test-key",
                model="test-model",
                base_url="http://example.test",
                artifact_dir=Path(tmpdir),
            )

            with patch("llm_tty.llm_client.request.urlopen", return_value=FakeResponse()):
                with self.assertRaisesRegex(LLMError, "empty assistant content"):
                    client.complete([{"role": "user", "content": "hello"}])

            artifacts = list(Path(tmpdir).glob("*_empty_assistant_content.json"))
            self.assertEqual(len(artifacts), 1)

    def test_complete_records_artifact_for_non_json_response(self) -> None:
        class FakeResponse:
            status = 200

            def __init__(self) -> None:
                self.headers = {"Content-Type": "text/html"}

            def read(self) -> bytes:
                return b"<html>oops</html>"

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb) -> None:
                return None

        with tempfile.TemporaryDirectory() as tmpdir:
            client = LLMClient(
                api_key="test-key",
                model="test-model",
                base_url="http://example.test",
                artifact_dir=Path(tmpdir),
            )

            with patch("llm_tty.llm_client.request.urlopen", return_value=FakeResponse()):
                with self.assertRaisesRegex(LLMError, "non-JSON response"):
                    client.complete([{"role": "user", "content": "hello"}])

            artifacts = list(Path(tmpdir).glob("*_non_json_response.json"))
            self.assertEqual(len(artifacts), 1)


if __name__ == "__main__":
    unittest.main()
