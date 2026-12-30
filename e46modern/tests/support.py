"""Synthetic test doubles only; no installed serial module or hardware required."""

import importlib.util
from pathlib import Path
from types import ModuleType, SimpleNamespace

TOOLS = Path(__file__).resolve().parents[1] / "windows" / "tools"
IDENT = b"\x12\x04\x00\x16"
GOOD = b"\x12\x08\xa0TEST\xac"


def load_tool(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeSerial:
    def __init__(self, chunks: list[bytes], written: int = 4) -> None:
        self.chunks = list(chunks)
        self.timeout = 0.0
        self.writes: list[bytes] = []
        self.reads: list[tuple[int, float]] = []
        self.reset = False
        self.written = written
        self.opened = False
        self.closed = False
        self.open_error = False
        self.port = ""
        self.baudrate = 0
        self.bytesize = 0
        self.parity = ""
        self.stopbits = 0
        self.xonxoff = True
        self.rtscts = True
        self.dsrdtr = True
        self.dtr = True
        self.rts = True
        self.dsr = True
        self.ri = False
        self.cts = False
        self.cd = False

    def open(self) -> None:
        assert self.port == "COM3"
        assert (self.baudrate, self.bytesize, self.parity, self.stopbits) == (9600, 8, "E", 1)
        assert not any((self.dtr, self.rts, self.xonxoff, self.rtscts, self.dsrdtr))
        self.opened = True
        if self.open_error:
            raise OSError("synthetic port busy")

    def close(self) -> None:
        self.closed = True

    def reset_input_buffer(self) -> None:
        assert not self.writes
        self.reset = True

    def write(self, data: bytes) -> int:
        assert self.reset
        self.writes.append(data)
        return self.written

    def read(self, size: int) -> bytes:
        self.reads.append((size, self.timeout))
        result = self.chunks.pop(0)
        assert len(result) <= size
        return result


def serial_module(fake: FakeSerial) -> SimpleNamespace:
    return SimpleNamespace(Serial=lambda: fake, EIGHTBITS=8, PARITY_EVEN="E", STOPBITS_ONE=1)
