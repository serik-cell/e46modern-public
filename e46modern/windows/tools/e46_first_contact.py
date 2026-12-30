# /// script
# requires-python = ">=3.13"
# dependencies = ["pyserial==3.5"]
# ///
"""Human-operated, single-request DS2 identification. No other vehicle commands."""

import argparse
import json
import logging
import os
import re
import sys
from datetime import UTC, datetime
from functools import reduce
from operator import xor
from pathlib import Path
from typing import Any, Final, Protocol

TOOL = "e46_first_contact"
VERSION = "0.0.1"
IDENT_FRAME: Final = bytes.fromhex("12 04 00 16")
UNTESTED_ON_VEHICLE = True
SERIAL_SETTINGS = {
    "baudrate": 9600,
    "bytesize": 8,
    "parity": "E",
    "stopbits": 1,
    "dtr": False,
    "rts": False,
    "xonxoff": False,
    "rtscts": False,
    "dsrdtr": False,
    "write_timeout": 0.5,
    "echo_timeout": 0.5,
    "header_timeout": 2.0,
    "body_timeout": 0.5,
    "inter_byte_timeout": 0.5,
}
CHECKLIST = (
    "For this 2001 E46, the switch must bridge OBD pins 7 and 8: verify with a "
    "multimeter, cable unplugged from both car and PC.",
    "Never move the switch while plugged into the car.",
    "Connect battery charger/support for any session longer than a few minutes.",
    "First contact: ignition position II, engine off; laptop on mains power.",
)
LOG = logging.getLogger(TOOL)


def checksum(data: bytes) -> int:
    return reduce(xor, data, 0)


def check_ident_constant() -> None:
    if IDENT_FRAME != b"\x12\x04\x00\x16" or checksum(IDENT_FRAME[:-1]) != IDENT_FRAME[-1]:
        raise ValueError("The fixed identification request failed its self-check")


check_ident_constant()


def format_hex(data: bytes) -> str:
    return data.hex(" ").upper()


def format_ascii(data: bytes) -> str:
    return "".join(chr(byte) if 32 <= byte <= 126 else "." for byte in data)


def validate_frame(frame: bytes) -> dict[str, bool]:
    return {
        "address_ok": bool(frame) and frame[0] == 0x12,
        "length_ok": 4 <= len(frame) <= 255 and frame[1] == len(frame),
        "checksum_ok": len(frame) >= 4 and checksum(frame[:-1]) == frame[-1],
    }


def status_meaning(status: int) -> str:
    return {
        0xA0: "OK",
        0xA1: "busy",
        0xA2: "rejected",
        0xB0: "parameter error",
        0xB1: "function error",
        0xB2: "number error",
        0xFF: "NACK",
    }.get(status, "unknown")


def com_port(value: str) -> str:
    if not re.fullmatch(r"COM[1-9][0-9]*", value, re.IGNORECASE):
        raise argparse.ArgumentTypeError("port must be COM followed by a positive number")
    return value.upper()


def new_record(port: str) -> dict[str, Any]:
    return {
        "tool": TOOL,
        "version": VERSION,
        "utc_start": datetime.now(UTC).isoformat(),
        "utc_end": None,
        "port": port,
        "serial_settings": dict(SERIAL_SETTINGS),
        "bytes_sent": "",
        "transmission_attempted": False,
        "bytes_written": None,
        "echo": "",
        "response": "",
        "validation": {},
        "status_meaning": None,
        "untested_on_vehicle": UNTESTED_ON_VEHICLE,
    }


def session_path() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if not local or not Path(local).is_absolute():
        raise OSError("LOCALAPPDATA must be an absolute path")
    folder = (Path(local) / "e46modern" / "sessions").resolve()
    if folder.is_relative_to(Path(__file__).resolve().parents[2]):
        raise OSError("Session records must remain outside the repository")
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{datetime.now(UTC):%Y%m%dT%H%M%S.%fZ}-{TOOL}.json"


def save_record(path: Path, record: dict[str, Any]) -> None:
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


class SerialConnection(Protocol):
    @property
    def timeout(self) -> float | None: ...
    @timeout.setter
    def timeout(self, timeout: float | None) -> None: ...

    def reset_input_buffer(self) -> None: ...
    def write(self, data: bytes, /) -> int | None: ...
    def read(self, size: int) -> bytes: ...


def exchange_ident(ser: SerialConnection, record: dict[str, Any]) -> bool:
    """One fixed write; pyserial read(size) accumulates bytes up to its timeout."""
    check_ident_constant()
    ser.reset_input_buffer()
    ser.timeout = 0.5
    record["transmission_attempted"] = True
    written = ser.write(IDENT_FRAME)
    record["bytes_written"] = written
    record["bytes_sent"] = format_hex(IDENT_FRAME[: written or 0])
    if written != len(IDENT_FRAME):
        record["error"] = "incomplete write; stopped without retry"
        return False

    echo = ser.read(4)
    record["echo"] = format_hex(echo)
    record["validation"]["echo_ok"] = echo == IDENT_FRAME
    if echo != IDENT_FRAME:
        record["error"] = (
            "no echo: the cable's K-Line side is not powered (OBD pin 16) or not connected"
            if not echo
            else "wrong echo (or incomplete echo); stopped without retry"
        )
        return False

    ser.timeout = 2.0
    header = ser.read(2)
    record["response"] = format_hex(header)
    if len(header) != 2:
        record["validation"]["header_ok"] = False
        record["error"] = "timeout on response header"
        return False
    record["validation"]["header_ok"] = True
    if header[0] != 0x12 or not 4 <= header[1] <= 255:
        record["validation"].update(validate_frame(header))
        record["error"] = "invalid response address or length"
        return False

    ser.timeout = 0.5
    response = header + ser.read(header[1] - 2)
    record["response"] = format_hex(response)
    validation = validate_frame(response)
    record["validation"].update(validation)
    if not all(validation.values()):
        record["error"] = "invalid or incomplete response; check length, address and checksum"
        return False
    record["status_meaning"] = status_meaning(response[2])
    record["validation"]["status_ok"] = response[2] == 0xA0
    if response[2] != 0xA0:
        record["error"] = "ECU did not return OK"
        return False
    return True


def contact_hardware(port: str, record: dict[str, Any]) -> bool:
    """Called only after the interactive confirmation in main."""
    import serial

    ser = serial.Serial()
    try:
        ser.port = port
        ser.baudrate = 9600
        ser.bytesize = serial.EIGHTBITS
        ser.parity = serial.PARITY_EVEN
        ser.stopbits = serial.STOPBITS_ONE
        ser.xonxoff = False
        ser.rtscts = False
        ser.dsrdtr = False
        ser.timeout = 0.5
        ser.write_timeout = 0.5
        ser.inter_byte_timeout = 0.5
        ser.dtr = False
        ser.rts = False
        ser.open()
        return exchange_ident(ser, record)
    finally:
        ser.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, type=com_port, metavar="COMn")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    record = new_record(args.port)
    try:
        path = session_path()
        save_record(path, record)  # Fail before touching hardware if logging is unavailable.
    except OSError:
        LOG.error("Cannot create a session record under %LOCALAPPDATA%\\e46modern\\sessions")
        return 2

    code = 2
    try:
        if sys.platform != "win32":
            record["error"] = "Hardware access requires native Windows"
        elif not sys.stdin.isatty():
            record["error"] = "Refusing first contact: stdin must be an interactive TTY"
        else:
            LOG.info(
                "Will send exactly once: %s (DS2 engine identification)", format_hex(IDENT_FRAME)
            )
            for item in CHECKLIST:
                LOG.info("Checklist: %s", item)
            if input("Type READ ONLY IDENT to proceed: ") != "READ ONLY IDENT":
                record["error"] = "Confirmation did not match; nothing sent"
            else:
                code = 0 if contact_hardware(args.port, record) else 1
    except (OSError, ImportError):
        record["error"] = "Serial environment error: port busy, unavailable, or disconnected"
    except (KeyboardInterrupt, EOFError):
        record["error"] = "Interrupted; no retry will be attempted"
    finally:
        record["utc_end"] = datetime.now(UTC).isoformat()
        record["exit_code"] = code
        if record["response"]:
            response = bytes.fromhex(record["response"])
            LOG.info("Response: %s", record["response"])
            LOG.info("Data ASCII (unparsed): %s", format_ascii(response[3:-1]))
        if record["status_meaning"]:
            LOG.info("Status: %s", record["status_meaning"])
        if "error" in record:
            LOG.error("%s", record["error"])
        try:
            save_record(path, record)
            LOG.info("Session record saved under %LOCALAPPDATA%\\e46modern\\sessions")
        except OSError:
            LOG.error("Could not finalize the session record; do not retry automatically")
            code = 2
    return code


if __name__ == "__main__":
    raise SystemExit(main())
