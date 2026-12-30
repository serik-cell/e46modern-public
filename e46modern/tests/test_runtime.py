import argparse
import json
import os
import sys
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from tests.support import GOOD, IDENT, TOOLS, FakeSerial, load_tool, serial_module
from tests.test_preflight import port


class RuntimeTests(unittest.TestCase):
    def test_serial_setup_before_open_and_close(self) -> None:
        for tool in ("e46_preflight", "e46_first_contact"):
            for busy in (False, True):
                with self.subTest(tool=tool, busy=busy):
                    module = load_tool(tool)
                    fake = FakeSerial([IDENT, GOOD[:2], GOOD[2:]])
                    fake.open_error = busy
                    with patch.dict(sys.modules, {"serial": serial_module(fake)}):
                        if tool == "e46_preflight":
                            args = ("COM3",)
                            run = module.read_modem_lines
                        else:
                            args = ("COM3", module.new_record("COM3"))
                            run = module.contact_hardware
                        if busy:
                            with self.assertRaisesRegex(OSError, "port busy"):
                                run(*args)
                        else:
                            result = run(*args)
                            if tool == "e46_preflight":
                                self.assertEqual(
                                    result, {"DSR": True, "RI": False, "CTS": False, "CD": False}
                                )
                            else:
                                self.assertTrue(result)
                    self.assertTrue(fake.opened)
                    self.assertTrue(fake.closed)
                    expected = [] if busy or tool == "e46_preflight" else [IDENT]
                    self.assertEqual(fake.writes, expected)

    def test_serial_close_on_response_failure(self) -> None:
        module = load_tool("e46_first_contact")
        fake = FakeSerial([b""])
        with patch.dict(sys.modules, {"serial": serial_module(fake)}):
            self.assertFalse(module.contact_hardware("COM3", module.new_record("COM3")))
        self.assertTrue(fake.closed)
        self.assertEqual(fake.writes, [IDENT])

    def test_session_records_outside_repo(self) -> None:
        for tool in ("e46_preflight", "e46_first_contact"):
            with self.subTest(tool=tool), TemporaryDirectory() as temp:
                module = load_tool(tool)
                with patch.dict(os.environ, {"LOCALAPPDATA": temp}):
                    path = module.session_path()
                    record = {"tool": tool, "version": "0.0.1", "response": "12 04 A0 B6"}
                    module.save_record(path, record)
                self.assertEqual(path.parent, Path(temp) / "e46modern" / "sessions")
                self.assertTrue(path.name.endswith(f"-{tool}.json"))
                self.assertEqual(json.loads(path.read_text(encoding="utf-8")), record)

    def test_session_records_reject_repo_and_missing_environment(self) -> None:
        for tool in ("e46_preflight", "e46_first_contact"):
            module = load_tool(tool)
            for local in ("", "relative", str(TOOLS.parent.parent)):
                with self.subTest(tool=tool, local=local):
                    with patch.dict(os.environ, {"LOCALAPPDATA": local}):
                        with self.assertRaises(OSError):
                            module.session_path()

    def test_com_argument_rejects_non_com_devices(self) -> None:
        for tool in ("e46_preflight", "e46_first_contact"):
            module = load_tool(tool)
            self.assertEqual(module.com_port("com12"), "COM12")
            for invalid in ("COM0", "COM01", "COM3 extra", "/dev/ttyUSB0", "socket://example"):
                with self.subTest(tool=tool, invalid=invalid):
                    with self.assertRaises(argparse.ArgumentTypeError):
                        module.com_port(invalid)

    def test_preflight_no_cable_records_failed_check_without_opening(self) -> None:
        module = load_tool("e46_preflight")
        with TemporaryDirectory() as temp:
            with (
                patch.dict(os.environ, {"LOCALAPPDATA": temp}),
                patch.object(module, "sys", SimpleNamespace(platform="win32")),
                patch.object(module, "enumerate_ports", return_value=[]),
                patch.object(module, "read_modem_lines") as modem,
                self.assertLogs(module.LOG, level="INFO") as logs,
            ):
                self.assertEqual(module.main([]), 1)
                modem.assert_not_called()
            self.assertTrue(any("no FTDI device found" in line for line in logs.output))
            paths = list(Path(temp).rglob("*.json"))
            self.assertEqual(len(paths), 1)
            record = json.loads(paths[0].read_text(encoding="utf-8"))
            self.assertEqual(record["exit_code"], 1)
            self.assertEqual(record["bytes_sent"], "")
            self.assertGreaterEqual(
                datetime.fromisoformat(record["utc_end"]),
                datetime.fromisoformat(record["utc_start"]),
            )

    def test_preflight_candidate_and_busy_port(self) -> None:
        module = load_tool("e46_preflight")
        with TemporaryDirectory() as temp:
            with (
                patch.dict(os.environ, {"LOCALAPPDATA": temp}),
                patch.object(module, "sys", SimpleNamespace(platform="win32")),
                patch.object(module, "enumerate_ports", return_value=[port()]),
                patch.object(module, "read_latency", return_value={"state": "access denied"}),
                patch.object(module, "read_modem_lines", side_effect=OSError("synthetic busy")),
                self.assertLogs(module.LOG, level="INFO") as logs,
            ):
                self.assertEqual(module.main(["--open-port", "COM3"]), 2)
            self.assertTrue(any("port busy" in line for line in logs.output))
            record = json.loads(next(Path(temp).rglob("*.json")).read_text(encoding="utf-8"))
            self.assertEqual(record["exit_code"], 2)
            self.assertEqual(record["bytes_sent"], "")

    def test_checklists_stay_in_sync(self) -> None:
        preflight = load_tool("e46_preflight")
        contact = load_tool("e46_first_contact")
        self.assertEqual(preflight.CHECKLIST, contact.CHECKLIST)

    def test_help_requires_no_serial_or_session(self) -> None:
        for tool in ("e46_preflight", "e46_first_contact"):
            module = load_tool(tool)
            with (
                patch.dict(sys.modules, {"serial": None}),
                patch.object(module, "session_path") as path,
                patch("sys.stdout"),
                self.assertRaises(SystemExit) as result,
            ):
                module.main(["--help"])
            self.assertEqual(result.exception.code, 0)
            path.assert_not_called()
