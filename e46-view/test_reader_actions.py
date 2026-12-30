"""No hardware, real CLI, user sessions or reader plans are executed here."""

import unittest
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

import e46_ms43
import e46_preflight
import reader_actions as actions


class ReaderActionTests(unittest.TestCase):
    def setUp(self):
        self.item = SimpleNamespace(
            device="COM7", vid=0x0403, pid=0x6001, serial_number="DEMO", location="test"
        )
        self.preflight = SimpleNamespace(
            enumerate_ports=Mock(return_value=[self.item]),
            is_ftdi_candidate=e46_preflight.is_ftdi_candidate,
            counterfeit_indicators=e46_preflight.counterfeit_indicators,
        )
        self.device = actions.candidates(self.preflight)["COM7"]
        self.when = datetime.now(UTC) - timedelta(minutes=5)
        self.check = self.when.strftime("%Y%m%d%H%M%S%f")
        self.history = SimpleNamespace(
            latest={"check": (self.when, {"port": "COM7", "utc_end": self.when.isoformat()})},
            ident={},
        )
        self.b = SimpleNamespace(
            reader=SimpleNamespace(preflight=self.preflight, main=Mock(return_value=1)),
            history=Mock(return_value=self.history),
            timestamp=datetime.fromisoformat,
            summarize=Mock(),
        )

    def test_strict_contract(self):
        self.assertEqual(set(actions.PLANS), set(e46_ms43.LIVE_MODES))
        for mode in actions.PLANS:
            tag = "initial" if mode == "check" else self.check
            args = (mode, "COM7", self.device, tag)
            self.assertEqual(actions.plan_args(args), args)
        for args in (
            ("ident", "COM7", self.device, self.check),
            ("faults", "COM7", self.device, "initial"),
            ("check", "COM7", self.device, self.check),
            ("ron", "COM0", self.device, self.check),
            ("ron", "COM7\n", self.device, self.check),
            ("ron", "COM7", "bad", self.check),
            ("ron", "COM7", self.device, self.check, "--port"),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                actions.plan_args(args)

    def test_port_identity_and_filters(self):
        self.assertNotIn("DEMO", str(actions.candidates(self.preflight)))
        self.item.serial_number = "CHANGED"
        with self.assertRaises(ValueError):
            actions.validate_context(self.b, "check", "COM7", self.device, "initial")
        self.item.serial_number = "00000"
        self.assertEqual(actions.candidates(self.preflight), {})
        self.item.serial_number = "DEMO"
        self.item.pid = 0x1234
        self.assertEqual(actions.candidates(self.preflight), {})
        self.item.pid = 0x6001
        self.preflight.enumerate_ports.return_value = [self.item, self.item]
        with self.assertRaises(ValueError):
            actions.candidates(self.preflight)

    def test_reject_stale_wrong_port_failed_check_and_saved_shadow(self):
        args = (self.b, "shadow", "COM7", self.device, self.check)
        actions.validate_context(*args)
        with self.assertRaises(ValueError):
            actions.validate_context(*args[:-1], "0" * 20)
        with (
            patch.dict(self.history.latest["check"][1], port="COM8"),
            self.assertRaises(ValueError),
        ):
            actions.validate_context(*args)
        with (
            patch.object(self.b, "summarize", side_effect=ValueError),
            self.assertRaises(ValueError),
        ):
            actions.validate_context(*args)
        saved = {"provisional_results": {"undecoded_shadow_payload": "private"}}
        self.history.latest["shadow"] = (self.when, saved)
        with self.assertRaises(ValueError):
            actions.validate_context(*args)
        self.b.reader.main.assert_not_called()

    def test_fake_reader_stops_on_cancel_and_requires_new_log(self):
        args = ["faults", "COM7", self.device, self.check]
        with (
            patch.object(actions, "exclusive", return_value=nullcontext()),
            patch.object(actions, "load_reader", return_value=self.b),
            patch.object(actions.sys, "stdin", Mock(isatty=Mock(return_value=True))),
            patch.object(actions.sys, "stdout", Mock(isatty=Mock(return_value=True))),
        ):
            self.assertEqual(actions.operator(None, args), 1)
            self.b.reader.main.assert_called_once_with(["faults", "--port", "COM7"])
            self.b.reader.main.return_value = 0
            self.history.latest["faults"] = self.history.latest["check"]
            with self.assertRaises(ValueError):
                actions.operator(None, args)
            self.b.reader.main.side_effect = self.fake_success
            self.assertEqual(actions.operator(None, args), 0)

    def fake_success(self, args):
        now = datetime.now(UTC)
        self.history.latest[args[0]] = (now, {"port": "COM7", "utc_end": now.isoformat()})
        return 0
