import unittest

from llm_tty.boundary_detectors import PromptDetector
from llm_tty.pty_bridge import Frame
from llm_tty.runtime import TurnResult, read_turn


class FakeBridge:
    def __init__(self, frames: list[Frame], exit_code: int = 0) -> None:
        self._frames = frames
        self._exit_code = exit_code
        self.calls: list[object] = []

    def read_frame(self, boundary_checker=None) -> Frame:  # type: ignore[no-untyped-def]
        self.calls.append(boundary_checker)
        frame = self._frames.pop(0)
        if boundary_checker is not None and frame.reason == "raw":
            boundary = boundary_checker(frame.text)
            if boundary:
                return Frame(text=frame.text, reason="boundary", boundary=boundary)
        return frame

    def wait(self) -> int:
        return self._exit_code


class BoundaryDetectorsTest(unittest.TestCase):
    def test_read_turn_stops_on_boundary_from_bridge(self) -> None:
        detector = PromptDetector(patterns=[])
        detector.detect = lambda text: "[llm-tty]$ " if text.endswith("[llm-tty]$ ") else ""  # type: ignore[method-assign]
        bridge = FakeBridge([Frame(text="output\n[llm-tty]$ ", reason="raw")])

        turn = read_turn(bridge, detector, current_prompt="")

        self.assertEqual(turn, TurnResult(output="output\n[llm-tty]$ ", prompt="[llm-tty]$ ", exit_code=None))
        self.assertEqual(len(bridge.calls), 1)
        self.assertIsNotNone(bridge.calls[0])

    def test_read_turn_waits_for_eof_exit_code(self) -> None:
        detector = PromptDetector(patterns=[])
        bridge = FakeBridge([Frame(text="bye\n", reason="eof")], exit_code=7)

        turn = read_turn(bridge, detector, current_prompt="")

        self.assertEqual(turn, TurnResult(output="bye\n", prompt="", exit_code=7))


if __name__ == "__main__":
    unittest.main()
