"""Exercise native operator flow using synthetic port, clock and terminal doubles."""

import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import e46_ms43 as cli
from ms43_reads import Read, ReadError, identification

from tests.support import FakeSerial, serial_module
from tests.test_ms43_reads import FAKE_IDENT, references, reply, slot


def engine(volts_raw: int = 125, speed: int = 0) -> bytes:
    payload = bytearray(41)
    payload[40] = volts_raw
    payload[2] = speed
    return reply(bytes(payload))


class Cable(FakeSerial):
    def __init__(self) -> None:
        super().__init__([])
        self.frames = {
            Read.IDENT: FAKE_IDENT,
            Read.ENGINE: engine(),
            Read.CALIBRATION: reply(b"430037"),
            Read.PROGRAM: reply(b"430037"),
            Read.DATASET: reply(b"C123abcd"),
            Read.REFERENCES: references(0x3C40),
            Read.UIF01: slot(7_000_000),
            Read.FAULT_COUNT: reply(b"\x01" + bytes(4)),
            Read.STORED: reply(b"\xe4" + bytes(9)),
            Read.SHADOW: reply(b"\x00"),
            Read.VANOS: reply(bytes(12)),
            Read.TRIMS: reply(bytes(9)),
            Read.IDLE: reply(bytes(26)),
            Read.RON: reply(b"\x80\x00"),
            Read.SWITCHES: reply(bytes(6)),
            **{x: reply(bytes(2)) for x in (Read.PRE1, Read.PRE2, Read.POST1, Read.POST2)},
        }
        self.trailing = b""
        self.in_waiting = 0
        self.dsr = True
        self.echo_override: bytes | None = None
        self.partial = False
        self.interrupt = False

    def write(self, data: bytes) -> int:
        assert self.reset
        assert not self.chunks
        self.writes.append(data)
        frame = self.frames[Read(data)]
        self.chunks.extend([self.echo_override or data, frame[:2], frame[2:], self.trailing])
        if self.interrupt:
            raise OSError("private exception marker")
        return len(data) - int(self.partial)


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"LOCALAPPDATA": str(self.folder)}))
        self.tty = Mock(return_value=True)
        self.enterContext(
            patch.object(
                cli,
                "sys",
                SimpleNamespace(platform="win32", stdin=SimpleNamespace(isatty=self.tty)),
            )
        )
        self.prompt = self.enterContext(patch("builtins.input"))
        self.baseline = identification(FAKE_IDENT)
        self.device = SimpleNamespace(vid=0x0403, pid=0x6001, device="COM3", serial_number="TEST")
        self.enum = self.enterContext(
            patch.object(cli.preflight, "enumerate_ports", return_value=[self.device])
        )
        self.cable = Cable()
        self.factory = Mock(return_value=self.cable)
        serial = serial_module(self.cable)
        serial.Serial = self.factory
        self.enterContext(patch.dict("sys.modules", {"serial": serial}))
        self.output = self.enterContext(redirect_stdout(io.StringIO()))
        self.errors = self.enterContext(redirect_stderr(io.StringIO()))

    def run_live(self, mode: str = "software") -> int:
        self.prompt.return_value = f"READ ONLY {mode.upper()}"
        with patch.object(cli, "saved_ident", return_value={"ident": self.baseline}):
            return cli.main([mode, "--port", "COM3"])

    def test_baseline_required_and_each_index_compared(self) -> None:
        self.assertEqual(cli.main(["software", "--port", "COM3"]), 1)
        self.factory.assert_not_called()
        self.prompt.assert_not_called()
        for field in self.baseline:
            cable = Cable()
            self.factory.return_value = cable
            with patch.dict(self.baseline, {field: "99"}):
                self.assertEqual(self.run_live("assembly"), 1)
            self.assertEqual(cable.writes, [Read.IDENT.value])
            self.assertTrue(cable.closed)

    def test_stationary_modes_reject_abnormal_rpm(self) -> None:
        for rpm in (499, 1201, 3500):
            cable = Cable()
            self.factory.return_value = cable
            cable.frames[Read.ENGINE] = reply(rpm.to_bytes(2, "big") + engine()[5:-1])
            self.assertEqual(self.run_live("idle"), 1)
            self.assertEqual(cable.writes, [Read.IDENT.value, Read.ENGINE.value])

    def test_exact_transcripts(self) -> None:
        cases = {
            "check": [],
            "software": [Read.CALIBRATION, Read.PROGRAM, Read.DATASET],
            "assembly": [Read.REFERENCES, Read.UIF01],
            "faults": [Read.FAULT_COUNT, Read.STORED],
            "shadow": [Read.SHADOW],
            "snapshot": [Read.VANOS, Read.TRIMS],
            "idle": [Read.SWITCHES, Read.IDLE],
            "oxygen": [Read.PRE1, Read.PRE2, Read.POST1, Read.POST2],
            "ron": [Read.RON],
        }
        self.assertEqual(set(cases), set(cli.LIVE_MODES))
        for mode, tail in cases.items():
            with self.subTest(mode=mode):
                cable = Cable()
                self.factory.return_value = cable
                self.assertEqual(self.run_live(mode), 0)
                self.assertTrue(cable.closed)
                self.assertEqual(cable.writes, [x.value for x in [Read.IDENT, Read.ENGINE, *tail]])
                self.assertFalse(cable.chunks)
        logs = list(self.folder.rglob("*.json"))
        self.assertEqual(len(logs), len(cases))
        for path in logs:
            data = json.loads(path.read_text())
            self.assertEqual(data["state"], "complete")
            self.assertTrue(all(x["validated"] for x in data["steps"]))
            self.assertEqual(path.parent, self.folder / "e46modern" / "sessions")
        for value in [self.output.getvalue(), *(p.read_text() for p in logs)]:
            for marker in ["XXXXXXXXXX", "58 58 58 58", "serial_number", "response", "bytes_sent"]:
                self.assertNotIn(marker, value)

    def test_undecodable_shadow_reply_is_kept_after_one_request(self) -> None:
        payload = bytes(range(1, 57))
        self.cable.frames[Read.SHADOW] = reply(payload)
        self.assertEqual(self.run_live("shadow"), 1)
        self.assertEqual(
            self.cable.writes, [Read.IDENT.value, Read.ENGINE.value, Read.SHADOW.value]
        )
        (path,) = self.folder.rglob("*.json")
        data = json.loads(path.read_text())
        self.assertEqual((data["state"], data["exit_code"]), ("incomplete", 1))
        results = data["provisional_results"]
        self.assertEqual(bytes.fromhex(results["undecoded_shadow_payload"]), payload)
        self.assertEqual(results["shadow_checksum"], reply(payload)[-1])
        self.assertNotIn("provisional_shadow_entries", results)
        printed = self.output.getvalue() + self.errors.getvalue()
        self.assertNotIn(payload.hex(" "), printed)
        self.assertNotIn("undecoded_shadow_payload", printed)
        self.assertNotIn("shadow_checksum", printed)
        self.assertIn("SHADOW (60 bytes)", printed)
        self.assertIn("Reply kept", printed)
        self.assertIn("DME supply", printed)

    def test_shadow_save_error_does_not_expose_reply_or_claim_it_was_saved(self) -> None:
        payload = bytes([0xAB]) * 56
        self.cable.frames[Read.SHADOW] = reply(payload)
        with patch.object(cli, "_finish", side_effect=OSError) as finish:
            self.assertEqual(self.run_live("shadow"), 2)
        saved = finish.call_args.args[1]["provisional_results"]
        self.assertEqual(saved["undecoded_shadow_payload"], payload.hex(" "))
        printed = self.output.getvalue() + self.errors.getvalue()
        self.assertNotIn("ab ab", printed.lower())
        self.assertNotIn("undecoded_shadow_payload", printed)
        self.assertNotIn("shadow_checksum", printed)
        self.assertNotIn("Reply kept", printed)
        self.assertIn("could not be finalized", printed)
        self.assertTrue(self.cable.closed)

    def test_ron_requires_local_ident_and_exact_confirmation(self) -> None:
        self.assertEqual(cli.main(["ron", "--port", "COM3"]), 1)
        self.prompt.assert_not_called()
        self.prompt.side_effect = lambda _: "READ ONLY CHECK"
        self.assertEqual(self.run_live("ron"), 2)
        self.factory.assert_not_called()
        self.assertIn("READ ONLY RON", self.prompt.call_args.args[0])

    def test_ron_requires_matching_ident_and_stopped_engine(self) -> None:
        with patch.dict(self.baseline, {"hardware_index": "99"}):
            self.assertEqual(self.run_live("ron"), 1)
        self.assertEqual(self.cable.writes, [Read.IDENT.value])
        for frame in (
            engine(118),
            engine(148),
            engine(speed=1),
            reply(b"\x00\x01" + engine()[5:-1]),
        ):
            cable = Cable()
            self.factory.return_value = cable
            cable.frames[Read.ENGINE] = frame
            self.assertEqual(self.run_live("ron"), 1)
            self.assertEqual(cable.writes, [Read.IDENT.value, Read.ENGINE.value])

    def test_ron_bad_replies_fail_after_one_request(self) -> None:
        good = reply(b"\x80\x00")
        for invalid in (
            reply(b"\x01"),
            reply(bytes(3)),
            reply(bytes(2), 0xA1),
            good[:-1],
            good[:-1] + bytes([good[-1] ^ 1]),
            b"\x13" + good[1:],
        ):
            with self.subTest(frame=invalid):
                cable = Cable()
                self.factory.return_value = cable
                cable.frames[Read.RON] = invalid
                self.assertEqual(self.run_live("ron"), 1)
                self.assertEqual(
                    cable.writes,
                    [Read.IDENT.value, Read.ENGINE.value, bytes.fromhex("12 05 0B 93 8F")],
                )
                self.assertTrue(cable.closed)
        for path in self.folder.rglob("*.json"):
            record = json.loads(path.read_text())
            self.assertEqual(record["state"], "incomplete")
            self.assertNotIn("ron_factor", record["provisional_results"])

    def test_ron_stops_on_bad_echo_trailing_input_and_timeout(self) -> None:
        for failure in ("echo", "trailing", "timeout"):
            with self.subTest(failure=failure):
                cable = Cable()
                self.factory.return_value = cable

                def write(data: bytes, fault: str = failure, link: Cable = cable) -> int:
                    if data == Read.RON.value:
                        if fault == "echo":
                            link.echo_override = bytes(len(data))
                        elif fault == "trailing":
                            link.trailing = b"!"
                    return Cable.write(link, data)

                def clock(link: Cable = cable, fault: str = failure) -> float:
                    return 11.0 if fault == "timeout" and len(link.writes) == 3 else 0.0

                with (
                    patch.object(cable, "write", side_effect=write),
                    patch.object(cli.time, "monotonic", side_effect=clock),
                ):
                    self.assertEqual(self.run_live("ron"), 1)
                self.assertEqual(
                    cable.writes, [Read.IDENT.value, Read.ENGINE.value, Read.RON.value]
                )
                self.assertTrue(cable.closed)

    def test_confirmation_and_initial_log_precede_open(self) -> None:
        def confirm(message: str) -> str:
            self.factory.assert_not_called()
            self.assertIn("READ ONLY ASSEMBLY", message)
            data = json.loads(next(self.folder.rglob("*.json")).read_text())
            self.assertEqual(data["state"], "incomplete")
            self.assertEqual(data["steps"], [])
            return "READ ONLY SOFTWARE"

        self.prompt.side_effect = confirm
        self.assertEqual(self.run_live("assembly"), 2)
        self.factory.assert_not_called()

    def test_no_open_non_windows_non_tty_cancel_or_log_failure(self) -> None:
        with patch.object(cli.sys, "platform", "linux"):
            self.assertEqual(self.run_live(), 2)
        self.tty.return_value = False
        self.assertEqual(self.run_live(), 2)
        self.tty.return_value = True
        for local in ("", "relative", str(Path(__file__).resolve().parents[1])):
            with patch.dict(os.environ, {"LOCALAPPDATA": local}):
                self.assertEqual(self.run_live(), 2)
        with patch.object(Path, "open", side_effect=OSError):
            self.assertEqual(self.run_live(), 2)
        self.prompt.assert_not_called()
        for exc in (EOFError, KeyboardInterrupt):
            self.prompt.side_effect = exc
            self.assertEqual(self.run_live(), 2)
        self.factory.assert_not_called()

    def test_wrong_device_or_port(self) -> None:
        for attr, value in (("vid", 1), ("device", "COM5"), ("serial_number", "")):
            with patch.object(self.device, attr, value):
                self.assertEqual(self.run_live(), 1)
        self.prompt.assert_not_called()
        self.factory.assert_not_called()

    def test_disconnect_while_waiting_for_confirmation(self) -> None:
        self.enum.side_effect = [[self.device], []]
        self.assertEqual(self.run_live(), 1)
        self.factory.assert_not_called()

    def test_failed_replace_keeps_incomplete_record(self) -> None:
        with patch.object(Path, "replace", side_effect=OSError):
            self.assertEqual(self.run_live("check"), 2)
        self.assertTrue(self.cable.closed)
        log = json.loads(next(self.folder.rglob("*.json")).read_text())
        self.assertEqual(log["state"], "incomplete")
        self.assertIn('"exit_code": 2', self.output.getvalue())
        self.assertNotIn('"state": "complete"', self.output.getvalue())

    def test_no_raw_or_bypass_flags(self) -> None:
        for args in (
            ["saved", "--port", "COM3"],
            ["software"],
            ["unknown", "--port", "COM3"],
            ["faults", "--port", "COM3", "--force"],
            ["assembly", "--port", "COM3", "--address", "1"],
            ["snapshot", "--port", "COM0"],
            ["--help"],
        ):
            with self.assertRaises(SystemExit) as caught:
                cli.main(args)
            self.assertEqual(caught.exception.code, 0 if args == ["--help"] else 2)
        self.enum.assert_not_called()
        self.factory.assert_not_called()

    def test_no_transmission_when_busy_or_ignition_missing_or_stale(self) -> None:
        for attr, val in (("open_error", True), ("dsr", False), ("in_waiting", 1)):
            cable = Cable()
            self.factory.return_value = cable
            setattr(cable, attr, val)
            self.assertNotEqual(self.run_live(), 0)
            self.assertEqual(cable.writes, [])
            self.assertTrue(cable.closed)

    def test_stop_after_failed_ident(self) -> None:
        broken = [
            b"",
            b"\x12",
            b"\x12\x03",
            b"\x13\x04",
            FAKE_IDENT[:-1],
            FAKE_IDENT[:-1] + bytes([FAKE_IDENT[-1] ^ 1]),
            reply(b"", 0xA1),
            reply(b"", 0xA2),
            reply(b"7511571" + FAKE_IDENT[10:-1]),
            reply(b"7511570"),
        ]
        for frame in broken:
            with self.subTest(length=len(frame)):
                cable = Cable()
                self.factory.return_value = cable
                cable.frames[Read.IDENT] = frame
                self.assertEqual(self.run_live(), 1)
                self.assertEqual(cable.writes, [Read.IDENT.value])
                self.assertTrue(cable.closed)

    def test_no_retry_or_error_leak(self) -> None:
        for attr, val in (
            ("partial", True),
            ("trailing", b"!"),
            ("echo_override", b"1234"),
            ("interrupt", True),
        ):
            cable = Cable()
            self.factory.return_value = cable
            setattr(cable, attr, val)
            self.assertNotEqual(self.run_live(), 0)
            self.assertEqual(cable.writes, [Read.IDENT.value])
            self.assertTrue(cable.closed)
        self.assertNotIn("private exception marker", self.output.getvalue())

    def test_low_high_unknown_voltage_or_movement_stops_after_engine(self) -> None:
        for frame in (engine(118), engine(148), engine(0), engine(speed=12), reply(bytes(40))):
            cable = Cable()
            self.factory.return_value = cable
            cable.frames[Read.ENGINE] = frame
            self.assertEqual(self.run_live(), 1)
            self.assertEqual(cable.writes, [Read.IDENT.value, Read.ENGINE.value])
            self.assertTrue(cable.closed)

    def test_dme_voltage_summary_does_not_add_requests(self) -> None:
        for raw, expected, message in (
            (125, 0, "DME supply 12.70 V"),
            (118, 1, "DME supply 11.98 V"),
            (148, 1, "DME supply 15.03 V"),
        ):
            cable = Cable()
            cable.frames[Read.ENGINE] = engine(raw)
            self.factory.return_value = cable
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(self.run_live("check"), expected)
            self.assertIn(message, out.getvalue())
            self.assertIn("Terminal 15", out.getvalue())
            self.assertEqual(cable.writes, [Read.IDENT.value, Read.ENGINE.value])

    def test_voltage_window_and_rpm_policy(self) -> None:
        for value in (119, 147):
            cable = Cable()
            self.factory.return_value = cable
            cable.frames[Read.ENGINE] = engine(value)
            self.assertEqual(self.run_live("check"), 0)
        running = reply(b"\x03\x00" + engine()[5:-1])
        for mode in cli.LIVE_MODES:
            cable = Cable()
            self.factory.return_value = cable
            cable.frames[Read.ENGINE] = running
            if mode in ("snapshot", "idle", "oxygen"):
                self.assertEqual(self.run_live(mode), 0)
            else:
                self.assertEqual(self.run_live(mode), 1)
                self.assertEqual(len(cable.writes), 2)

    def test_timeout_mid_response_and_repeat_guard(self) -> None:
        for remaining_calls in (2, 3, 4):
            cable = Cable()
            self.factory.return_value = cable
            with patch.object(cli.time, "monotonic", side_effect=[0] * remaining_calls + [11]):
                self.assertEqual(self.run_live(), 1)
            self.assertEqual(cable.writes, [Read.IDENT.value])
            self.assertTrue(cable.closed)
        self.cable.reset_input_buffer()
        link = cli._Link(self.cable, {"steps": []})
        link.read(Read.IDENT)
        with self.assertRaises(ReadError):
            link.read(Read.IDENT)
        self.assertEqual(len(self.cable.writes), 1)

    def test_no_followup_after_clock_or_request_failure(self) -> None:
        with patch.object(cli.time, "monotonic", side_effect=[0, 12]):
            self.assertEqual(self.run_live(), 1)
        self.assertEqual(self.cable.writes, [])
        link = cli._Link(self.cable, {"steps": []})
        for item in (Read.ENGINE, "unknown", b""):
            with self.assertRaises(ReadError):
                link.read(item)  # pyright: ignore[reportArgumentType]
        self.assertEqual(self.cable.writes, [])
        self.cable.frames[Read.CALIBRATION] = reply(b"", 0xA1)
        self.assertEqual(self.run_live(), 1)
        self.assertEqual(len(self.cable.writes), 3)

    def test_no_unapproved_pointer_read(self) -> None:
        self.cable.frames[Read.REFERENCES] = references(0x3C41)
        self.assertEqual(self.run_live("assembly"), 1)
        self.assertEqual(
            self.cable.writes, [Read.IDENT.value, Read.ENGINE.value, Read.REFERENCES.value]
        )

    def test_saved_no_hardware_and_no_fallback_to_stale_success(self) -> None:
        self.assertEqual(cli.main(["saved"]), 1)
        folder = cli.sessions()
        folder.mkdir(parents=True)
        data = {
            "tool": "e46_first_contact",
            "transmission_attempted": True,
            "bytes_sent": "12 04 00 16",
            "bytes_written": 4,
            "echo": "12 04 00 16",
            "exit_code": 0,
            "utc_end": "done",
            "response": FAKE_IDENT.hex(),
        }
        (folder / "1-e46_first_contact.json").write_text(json.dumps(data))
        self.assertEqual(cli.main(["saved"]), 0)
        self.assertIn("not read", self.output.getvalue())
        self.assertNotIn("XXXXXXXXXX", self.output.getvalue())
        for key, value in (
            ("echo", ""),
            ("response", "bad"),
            ("exit_code", 1),
            ("response", "12 04 00 16"),
            ("response", "12"),
            ("response", "12 02"),
        ):
            (folder / "2-e46_first_contact.json").write_text(json.dumps({**data, key: value}))
            self.assertNotEqual(cli.main(["saved"]), 0)
        self.enum.assert_not_called()
        self.factory.assert_not_called()
        self.prompt.assert_not_called()
