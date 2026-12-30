import ast
import unittest
from functools import reduce
from operator import xor

from ms43_reads import Read

from tests.support import TOOLS


class SafetyTests(unittest.TestCase):
    def test_only_two_guarded_transmission_sites(self) -> None:
        for path in TOOLS.glob("*.py"):
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
            writes = [
                node
                for node in ast.walk(tree)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "write"
            ]
            with self.subTest(tool=path.name):
                if path.name == "e46_first_contact.py":
                    self.assertEqual(len(writes), 1)
                    self.assertEqual(ast.unparse(writes[0]), "ser.write(IDENT_FRAME)")
                elif path.name == "e46_ms43.py":
                    self.assertEqual(len(writes), 1)
                    self.assertEqual(ast.unparse(writes[0]), "self.ser.write(step.value)")
                else:
                    self.assertEqual(writes, [])
                    self.assertNotIn(".write(", source)

    def test_ms43_wire_vocabulary_is_exact(self) -> None:
        # Independent audit of every command, address and length, including UIF boundaries.
        commands = {
            "IDENT": "00",
            "REFERENCES": "0d",
            "CALIBRATION": "06 00 07 00 42 06",
            "PROGRAM": "06 00 0e ff ba 06",
            "DATASET": "06 00 07 00 00 08",
            "FAULT_COUNT": "04 00",
            "STORED": "04 01",
            "SHADOW": "14 01",
            "ENGINE": "0b 03",
            "VANOS": "0b 90",
            "TRIMS": "0b 91",
            "IDLE": "0b 92",
            "RON": "0b 93",
            "SWITCHES": "0b 04",
            "PRE1": "0b 02 0e 00 00 01",
            "PRE2": "0b 02 0e 00 00 02",
            "POST1": "0b 02 0e 00 00 19",
            "POST2": "0b 02 0e 00 00 1a",
        }
        expected = {name: bytes.fromhex(body) for name, body in commands.items()}
        for index in range(14):
            address = 0x3C40 + index * 46 + 16
            expected[f"UIF{index + 1:02}"] = b"\x06" + address.to_bytes(4, "big") + b"\x0e"
        self.assertEqual({step.name: step.value[2:-1] for step in Read}, expected)
        for step in Read:
            with self.subTest(step=step):
                self.assertEqual(step.value[:2], bytes([0x12, len(step.value)]))
                self.assertEqual(reduce(xor, step.value), 0)

    def test_exchange_has_no_loops_or_recursive_retries(self) -> None:
        tree = ast.parse((TOOLS / "e46_first_contact.py").read_text(encoding="utf-8"))
        exchange = next(
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "exchange_ident"
        )
        self.assertFalse(any(isinstance(node, ast.For | ast.While) for node in ast.walk(exchange)))
        recursive = [
            node
            for node in ast.walk(exchange)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "exchange_ident"
        ]
        self.assertEqual(recursive, [])

    def test_hardware_imports_are_lazy(self) -> None:
        for path in TOOLS.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in tree.body:
                if isinstance(node, ast.Import):
                    self.assertFalse(any(alias.name.startswith("serial") for alias in node.names))
                elif isinstance(node, ast.ImportFrom):
                    self.assertFalse((node.module or "").startswith("serial"))

    def test_cli_has_no_payload_or_confirmation_bypass_options(self) -> None:
        tree = ast.parse((TOOLS / "e46_first_contact.py").read_text(encoding="utf-8"))
        arguments = [
            ast.literal_eval(node.args[0])
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_argument"
        ]
        self.assertEqual(arguments, ["--port"])
