"""Offline launch contracts. No real CLI, user profile, or clipboard."""

import os
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path


@unittest.skipUnless(os.name == "posix", "Ubuntu launcher")
class LauncherTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = self.root / "e46modern"
        self.project.mkdir()
        (self.project / "AGENTS.md").touch()
        (self.root / "project-path.txt").write_text(f"{self.project}\n")
        self.script = self.root / "terminal.sh"
        self.script.write_bytes(Path(__file__).with_name("terminal.sh").read_bytes())
        self.link = self.root / ".local/state/e46-view/codex-thread"
        self.link.parent.mkdir(parents=True)
        for name in ("codex", "claude"):
            stub = self.root / name
            stub.write_text('#!/bin/bash\nprintf "%s\\n" "$PWD" "$@"\n')
            stub.chmod(0o700)
            (self.root / f"{name}-path.txt").write_text(f"{stub}\n")

    def launch(self, name, *options):
        return subprocess.run(  # noqa: S603 - fixed Ubuntu launcher in a synthetic installation
            ["/bin/bash", str(self.script), name, uuid.uuid4().hex, *options],
            cwd=self.root,
            env={"HOME": str(self.root), "PATH": "/usr/bin:/bin", "TERM": "dumb"},
            input="pwd\nexit\n",
            text=True,
            capture_output=True,
            timeout=5,
            check=False,
        )

    def test_clients_independent(self):
        config = self.root / "codex-path.txt"
        config.unlink()
        for case in (None, "", "/missing/codex"):
            if case is not None:
                config.write_text(case)
            for name in ("Claude", "Bash"):
                with self.subTest(case=case, name=name):
                    result = self.launch(name)
                    self.assertEqual(result.returncode, 0)
                    self.assertEqual(result.stdout.strip(), str(self.project))
            self.assertEqual(self.launch("Codex").returncode, 69)

    def test_link_and_one_time_fallback(self):
        tid = str(uuid.uuid4())
        self.link.write_text(tid + "\n")
        self.assertEqual(self.launch("Codex").stdout.splitlines()[1:], ["resume", tid])
        self.assertEqual(self.launch("Claude").stdout.strip(), str(self.project))
        self.link.write_text("invalid\n")
        self.assertEqual(self.launch("Codex").returncode, 65)
        self.assertEqual(self.launch("Codex", "fresh").stdout.strip(), str(self.project))
        self.assertEqual(self.link.read_text(), "invalid\n")
        self.assertEqual(self.launch("Codex", "unknown").returncode, 2)
