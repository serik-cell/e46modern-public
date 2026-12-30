import importlib
import unittest
from importlib.metadata import version


class ToolchainTests(unittest.TestCase):
    def test_mcp_sdk(self) -> None:
        self.assertIsNotNone(importlib.import_module("mcp"))
        self.assertEqual(version("mcp"), "2.3.0")
