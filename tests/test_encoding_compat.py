from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import task_runner
from mecharashi.config import load_config
from mecharashi.task_model import GuiState


class Utf8BomCompatibilityTests(unittest.TestCase):
    def test_config_accepts_utf8_bom(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_bytes(
                b"\xef\xbb\xbf"
                + json.dumps({"paths": {"root": "D:\\Game"}}).encode("utf-8")
            )
            config = load_config(path)
        self.assertEqual(config.section("paths")["root"], "D:\\Game")

    def test_gui_state_accepts_utf8_bom(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gui_state.json"
            path.write_bytes(
                b"\xef\xbb\xbf"
                + json.dumps(
                    {"memory_storm": {"mode": "legacy", "count": 2}}
                ).encode("utf-8")
            )
            state = GuiState(path)
        self.assertEqual(state.memory_storm["mode"], "legacy")
        self.assertEqual(state.memory_storm["count"], 2)

    def test_queue_runner_accepts_utf8_bom(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "task_queue.json"
            path.write_bytes(
                b"\xef\xbb\xbf" + json.dumps({"tasks": []}).encode("utf-8")
            )
            code = task_runner.main(["--queue", str(path)])
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
