import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from typing import Any

from tests.support import load_tool


def port(**changes: Any) -> SimpleNamespace:
    values = {
        "device": "COM3",
        "description": "Synthetic FTDI",
        "vid": 0x0403,
        "pid": 0x6001,
        "serial_number": "TEST123",
    }
    values.update(changes)
    return SimpleNamespace(**values)


class FakeRegistry:
    HKEY_LOCAL_MACHINE = "HKLM"
    KEY_READ = 0x20019

    def __init__(self, denied: bool = False) -> None:
        self.denied = denied
        self.opened: list[str] = []
        self.instances = ["VID_0403+PID_6001+OTHER1A", "VID_0403+PID_6001+TEST123A"]

    def OpenKey(self, root: str, path: str, reserved: int, access: int):
        assert access == self.KEY_READ
        assert reserved == 0
        if self.denied:
            raise PermissionError("synthetic denial")
        self.opened.append(path)
        return nullcontext(path)

    def QueryInfoKey(self, key: str) -> tuple[int, int, int]:
        return len(self.instances), 0, 0

    def EnumKey(self, key: str, index: int) -> str:
        return self.instances[index]

    def QueryValueEx(self, key: str, name: str) -> tuple[int | str, int]:
        return {"LatencyTimer": 16, "PortName": "COM3"}[name], 0


class PreflightTests(unittest.TestCase):
    def setUp(self) -> None:
        self.preflight = load_tool("e46_preflight")

    def test_candidate_detection(self) -> None:
        self.assertTrue(self.preflight.is_ftdi_candidate(port()))
        self.assertFalse(self.preflight.is_ftdi_candidate(port(pid=0x0000)))
        self.assertFalse(self.preflight.is_ftdi_candidate(port(vid=None, pid=None)))
        self.assertFalse(self.preflight.is_ftdi_candidate(port(vid=0x1234)))
        report = self.preflight.describe_port(port(device="COM10"))
        self.assertTrue(report["legacy_com_warning"])
        self.assertTrue(report["ftdi_candidate"])

    def test_indicators(self) -> None:
        cases = [
            ({"pid": 0}, "PID 0x0000"),
            ({"serial_number": "A50285BI"}, "A50285BI"),
            ({"serial_number": ""}, "Empty"),
            ({"serial_number": None}, "Empty"),
            ({"serial_number": "000000"}, "all-zero"),
        ]
        for changes, fragment in cases:
            with self.subTest(changes=changes):
                warnings = self.preflight.counterfeit_indicators(port(**changes))
                self.assertTrue(any(fragment in warning for warning in warnings))
        self.assertEqual(self.preflight.counterfeit_indicators(port()), [])
        self.assertEqual(
            self.preflight.counterfeit_indicators(port(vid=0x1234, serial_number="")), []
        )

    def test_com_number(self) -> None:
        cases = [("COM1", 1), ("com9", 9), ("COM10", 10), ("COM256", 256)]
        for name, number in cases:
            with self.subTest(name=name):
                self.assertEqual(self.preflight.com_number(name), number)
        for name in ("COM0", "COM01", "/dev/ttyUSB0", "COM3x"):
            with self.subTest(name=name):
                self.assertIsNone(self.preflight.com_number(name))

    def test_registry_matching(self) -> None:
        cases = [
            ("VID_0403+PID_6001+TEST123A", "TEST123", True),
            ("vid_0403+pid_6001+test123", "TEST123", True),
            ("VID_0403+PID_6001+TEST1234A", "TEST123", False),
            ("VID_0403+PID_0000+TEST123A", "TEST123", False),
            ("VID_0403+PID_6001+TEST123A", "", False),
        ]
        for instance, serial_number, matches in cases:
            with self.subTest(instance=instance, serial_number=serial_number):
                self.assertIs(
                    self.preflight.registry_instance_matches(instance, serial_number), matches
                )

    def test_registry_read_only(self) -> None:
        registry = FakeRegistry()
        result = self.preflight.read_latency("TEST123", registry)
        self.assertEqual(
            result, {"state": "matched", "entries": [{"latency_ms": 16, "port_name": "COM3"}]}
        )
        self.assertEqual(len(registry.opened), 2)
        self.assertNotIn("OTHER1", registry.opened[-1])

    def test_registry_denied_and_missing(self) -> None:
        self.assertEqual(
            self.preflight.read_latency("TEST123", FakeRegistry(True)),
            {"state": "registry access denied"},
        )
        self.assertEqual(
            self.preflight.read_latency("MISSING", FakeRegistry())["state"],
            "no matching registry instance",
        )

    def test_registry_denied_for_matching_device(self) -> None:
        class DeviceDenied(FakeRegistry):
            def OpenKey(self, root: str, path: str, reserved: int, access: int):
                if "Device Parameters" in path:
                    raise PermissionError("synthetic denial")
                return super().OpenKey(root, path, reserved, access)

        self.assertEqual(
            self.preflight.read_latency("TEST123", DeviceDenied())["entries"],
            [{"state": "registry access denied"}],
        )
