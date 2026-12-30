"""Exercise the human confirmation gate with injected serial and terminal fakes."""

import json
import os
import sys
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock, patch

from tests.support import GOOD, IDENT, FakeSerial, load_tool, serial_module


class FirstContactCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.contact = load_tool("e46_first_contact")
        self.fake = FakeSerial([IDENT, GOOD[:2], GOOD[2:]])
        serial = serial_module(self.fake)
        self.factory = Mock(return_value=self.fake)
        serial.Serial = self.factory
        self.enterContext(patch.dict(sys.modules, {"serial": serial}))
        self.environment = SimpleNamespace(
            platform="win32", stdin=SimpleNamespace(isatty=Mock(return_value=True))
        )
        self.enterContext(patch.object(self.contact, "sys", self.environment))
        self.prompt = self.enterContext(patch("builtins.input", return_value="READ ONLY IDENT"))

    def run_main(self) -> tuple[int, dict[str, Any]]:
        with (
            TemporaryDirectory() as temp,
            patch.dict(os.environ, {"LOCALAPPDATA": temp}),
            self.assertLogs(self.contact.LOG, level="INFO"),
        ):
            code = self.contact.main(["--port", "COM3"])
            paths = list(Path(temp).rglob("*.json"))
            self.assertEqual(len(paths), 1)
            record = json.loads(paths[0].read_text(encoding="utf-8"))
        self.assertEqual(record["exit_code"], code)
        self.assertGreaterEqual(
            datetime.fromisoformat(record["utc_end"]),
            datetime.fromisoformat(record["utc_start"]),
        )
        return code, record

    def assert_no_contact(self, record: dict[str, Any]) -> None:
        self.factory.assert_not_called()
        self.assertFalse(self.fake.opened)
        self.assertEqual(self.fake.writes, [])
        self.assertFalse(record["transmission_attempted"])
        self.assertEqual(record["bytes_sent"], "")
        self.assertIsNone(record["bytes_written"])

    def test_native_windows_required_before_prompt(self) -> None:
        self.environment.platform = "linux"
        code, record = self.run_main()
        self.assertEqual(code, 2)
        self.assertIn("native Windows", record["error"])
        self.prompt.assert_not_called()
        self.assert_no_contact(record)

    def test_interactive_terminal_required_before_prompt(self) -> None:
        self.environment.stdin.isatty.return_value = False
        code, record = self.run_main()
        self.assertEqual(code, 2)
        self.assertIn("interactive TTY", record["error"])
        self.prompt.assert_not_called()
        self.assert_no_contact(record)

    def test_confirmation_must_match_exactly(self) -> None:
        for answer in ("", "yes", "read only ident", " READ ONLY IDENT", "READ ONLY IDENT "):
            with self.subTest(answer=answer):
                self.prompt.reset_mock()
                self.prompt.return_value = answer
                code, record = self.run_main()
                self.assertEqual(code, 2)
                self.assertIn("Confirmation did not match", record["error"])
                self.prompt.assert_called_once()
                self.assert_no_contact(record)

    def test_interrupted_confirmation_stops_without_contact(self) -> None:
        for interruption in (EOFError, KeyboardInterrupt):
            with self.subTest(interruption=interruption.__name__):
                self.prompt.reset_mock()
                self.prompt.side_effect = interruption
                code, record = self.run_main()
                self.assertEqual(code, 2)
                self.assertIn("Interrupted", record["error"])
                self.prompt.assert_called_once()
                self.assert_no_contact(record)

    def test_logging_failure_stops_before_prompt_or_contact(self) -> None:
        for operation in ("session_path", "save_record"):
            with (
                self.subTest(operation=operation),
                TemporaryDirectory() as temp,
                patch.dict(os.environ, {"LOCALAPPDATA": temp}),
                patch.object(
                    self.contact, operation, side_effect=OSError("synthetic storage error")
                ),
                self.assertLogs(self.contact.LOG, level="ERROR"),
            ):
                self.assertEqual(self.contact.main(["--port", "COM3"]), 2)
                self.prompt.assert_not_called()
                self.factory.assert_not_called()
                self.assertFalse(self.fake.opened)
                self.assertEqual(self.fake.writes, [])

    def test_exact_confirmation_allows_one_ident_after_initial_record(self) -> None:
        def confirm(prompt: str) -> str:
            self.assertIn("READ ONLY IDENT", prompt)
            paths = list(Path(os.environ["LOCALAPPDATA"]).rglob("*.json"))
            self.assertEqual(len(paths), 1)
            initial = json.loads(paths[0].read_text(encoding="utf-8"))
            self.assert_no_contact(initial)
            return "READ ONLY IDENT"

        self.prompt.side_effect = confirm
        code, record = self.run_main()
        self.assertEqual(code, 0)
        self.prompt.assert_called_once()
        self.factory.assert_called_once_with()
        self.assertTrue(self.fake.opened)
        self.assertTrue(self.fake.closed)
        self.assertEqual(self.fake.writes, [IDENT])
        self.assertTrue(record["transmission_attempted"])
        self.assertEqual(record["bytes_written"], 4)
        self.assertEqual(record["bytes_sent"], "12 04 00 16")
        self.assertTrue(all(record["validation"].values()))

    def test_disconnect_after_confirmation_preserves_attempt_without_retry(self) -> None:
        with patch.object(self.fake, "read", side_effect=OSError("synthetic disconnect")):
            code, record = self.run_main()
        self.assertEqual(code, 2)
        self.prompt.assert_called_once()
        self.factory.assert_called_once_with()
        self.assertTrue(self.fake.closed)
        self.assertEqual(self.fake.writes, [IDENT])
        self.assertTrue(record["transmission_attempted"])
        self.assertEqual(record["bytes_written"], 4)
        self.assertEqual(record["bytes_sent"], "12 04 00 16")
        self.assertIn("Serial environment error", record["error"])
