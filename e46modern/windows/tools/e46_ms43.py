"""Report the last local IDENT or run one human-confirmed MS43 read plan."""

import argparse
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import e46_first_contact as ident
import e46_preflight as preflight
from ms43_reads import PLANS, Read, ReadError, Results, engine_check, identification

TOOL = "e46_ms43"
VERSION = "0.4.2"
BUDGET_SECONDS = 10.0
LIVE_MODES = ("check", *PLANS)
STATIONARY_MODES = ("snapshot", "idle", "oxygen")


def sessions() -> Path:
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    if not local.is_absolute():
        raise OSError("LOCALAPPDATA required")
    folder = (local / "e46modern" / "sessions").resolve()
    if folder.is_relative_to(Path(__file__).resolve().parents[2]):
        raise OSError("Sessions must be outside the repository")
    return folder


def _validate(frame: bytes) -> None:
    if not all(ident.validate_frame(frame).values()):
        raise ReadError("Bad address, length or XOR checksum")
    if frame[2] != 0xA0:
        raise ReadError(f"DME status 0x{frame[2]:02X} ({ident.status_meaning(frame[2])})")


def saved_ident() -> Results:
    """Revalidate the latest first-contact record, with no port or raw output."""
    folder = sessions()
    path = max(folder.glob("*-e46_first_contact.json"), default=None)
    if path is None:
        raise ReadError("No previous first-contact record found")
    if path.resolve().parent != folder or path.stat().st_size > 32768:
        raise ReadError("Unexpected session file")
    return validate_saved_ident(json.loads(path.read_text(encoding="utf-8")))


def validate_saved_ident(data: object) -> Results:
    """Validate one first-contact record without selecting or reopening a file."""
    if (
        not isinstance(data, dict)
        or data.get("tool") != ident.TOOL
        or data.get("exit_code") != 0
        or not data.get("utc_end")
        or data.get("transmission_attempted") is not True
        or data.get("bytes_written") != 4
        or data.get("bytes_sent") != ident.format_hex(Read.IDENT.value)
        or data.get("echo") != data["bytes_sent"]
        or not isinstance(data.get("response"), str)
    ):
        raise ReadError("Latest IDENT session is incomplete or was unsuccessful")
    frame = bytes.fromhex(data["response"])
    _validate(frame)
    return {
        "source": "last saved IDENT, offline",
        "ident": identification(frame),
        "program_version": "not read",
        "assembly": "not read",
    }


class _Link:
    """Single outstanding request, exact echo and a quiet line between frames."""

    def __init__(self, ser: Any, record: Results) -> None:
        self.ser = ser
        self.record = record
        self.sent: set[Read] = set()
        self.deadline = time.monotonic() + BUDGET_SECONDS

    def _remaining(self) -> float:
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise ReadError("Session time limit reached")
        return remaining

    def _receive(self, size: int, timeout: float) -> bytes:
        # pyserial read(size) accumulates fragments up to the configured timeout.
        self.ser.timeout = min(self._remaining(), timeout)
        received = self.ser.read(size)
        if len(received) != size:
            raise ReadError(f"Short read ({len(received)} of {size} bytes)")
        return received

    def read(self, step: Read) -> bytes:
        if type(step) is not Read or step in self.sent:
            raise ReadError("Invalid or repeated step")
        if not self.sent and step is not Read.IDENT:
            raise ReadError("IDENT must come first")
        if not all(ident.validate_frame(step.value).values()):
            raise ReadError("Request constant failed validation")
        if self.ser.in_waiting or not self.ser.dsr:
            raise ReadError("Unexpected serial input or cable DSR absent")
        self.ser.write_timeout = min(self._remaining(), 0.5)
        self.sent.add(step)
        event = {"read": step.name, "validated": False}
        self.record["steps"].append(event)
        if self.ser.write(step.value) != len(step.value):
            raise ReadError("Incomplete transmission")
        if self._receive(len(step.value), 0.5) != step.value:
            raise ReadError("Wrong cable echo")
        header = self._receive(2, 2.0)
        if header[0] != 0x12 or header[1] < 4:
            raise ReadError("Bad DME header")
        frame = header + self._receive(header[1] - 2, 0.5)
        event["reply_length"] = len(frame)
        _validate(frame)
        self.ser.timeout = min(self._remaining(), 0.1)
        if self.ser.read(1):
            raise ReadError("Unexpected data after reply")
        self._remaining()
        event["validated"] = True
        return frame


def run_plan(port: str, mode: str, record: Results, baseline: dict[str, str] | None) -> None:
    import serial

    if mode not in LIVE_MODES:
        raise ReadError("Unknown read plan")
    ser = serial.Serial()
    try:
        ser.port = port
        ser.baudrate = 9600
        ser.bytesize = serial.EIGHTBITS
        ser.parity = serial.PARITY_EVEN
        ser.stopbits = serial.STOPBITS_ONE
        ser.dtr = ser.rts = False
        ser.dsrdtr = ser.rtscts = ser.xonxoff = False
        ser.timeout = ser.write_timeout = ser.inter_byte_timeout = 0.5
        ser.open()
        ser.reset_input_buffer()
        link = _Link(ser, record)
        results = record["provisional_results"]
        results["ident"] = identification(link.read(Read.IDENT))
        if mode != "check" and results["ident"] != baseline:
            raise ReadError("DME indexes differ from the saved IDENT. Review offline.")
        engine_check(link.read, results)
        rpm = results["engine"]["rpm"]
        if rpm:
            if mode not in STATIONARY_MODES:
                raise ReadError("Engine speed detected. This plan requires the engine off.")
            if not 500 <= rpm <= 1200:
                raise ReadError("Reported RPM outside the stationary idle range.")
        if mode != "check":
            PLANS[mode](link.read, results)
    finally:
        ser.close()


def check_cable(port: str) -> None:
    matches = [
        p
        for p in preflight.enumerate_ports()
        if p.device.upper() == port and preflight.is_ftdi_candidate(p)
    ]
    if len(matches) != 1 or preflight.counterfeit_indicators(matches[0]):
        raise ReadError("Check the selected FTDI cable with preflight first")


def _finish(path: Path, record: Results) -> None:
    """Keep the original incomplete record intact until the final JSON is ready."""
    tmp = path.with_suffix(".tmp")
    with tmp.open("x", encoding="utf-8") as output:
        json.dump(record, output, indent=2)
    tmp.replace(path)


def supply_summary(volts: float, terminal: float | None) -> str:
    line = f"DME supply {volts:.2f} V"
    if terminal is not None:
        line += f" | Terminal 15 {terminal:.2f} V"
    if not 12 <= volts <= 15:
        line += " | STOP. Outside reader limits."
    return line


def live(mode: str, port: str) -> int:
    if sys.platform != "win32" or not sys.stdin.isatty():
        print("Use interactive native Windows PowerShell.")
        return 2
    try:
        baseline = None if mode == "check" else saved_ident()["ident"]
        check_cable(port)
        folder = sessions()
        folder.mkdir(parents=True, exist_ok=True)
        now = datetime.now(UTC)
        path = folder / f"{now:%Y%m%dT%H%M%S.%fZ}-{TOOL}.json"
        record: Results = {
            "tool": TOOL,
            "version": VERSION,
            "mode": mode,
            "port": port,
            "utc_start": now.isoformat(),
            "steps": [],
            "provisional_results": {},
            "state": "incomplete",
            "warning": (
                "Unverified RPM, speed and voltage. Advisory single sample only. "
                "Verify vehicle and battery independently."
            ),
        }
        with path.open("x", encoding="utf-8") as initial:
            json.dump(record, initial)
    except ReadError as error:
        print(error)
        return 1
    except (ImportError, OSError, RuntimeError, ValueError):
        print("Cannot validate saved IDENT, check cable or create local record. Nothing sent.")
        return 2

    code = 2
    phrase = f"READ ONLY {mode.upper()}"
    try:
        print(f"Experimental MS43 {mode} read. IDENT and stationary voltage check first.")
        print(record["warning"])
        print("Parked, laptop on mains, verified cable switch. Never change while connected.")
        print("Use battery support for extended work. No retries.")
        if mode == "ron":
            print("Experimental knock adaptation only. Scaling unverified. No fuel grade inferred.")
        if mode in STATIONARY_MODES:
            print("Parking brake set, neutral or Park. First test at ignition II, engine off.")
            print("Later: safe stationary idle with exhaust extraction. No throttle or driving.")
            print("Shut down safely after the check.")
        else:
            print("Engine off. Use ignition II just before confirming. Switch off afterward.")
        if input(f"Type {phrase} to proceed: ") != phrase:
            record["error"] = "Confirmation did not match. Nothing sent."
        else:
            check_cable(port)
            run_plan(port, mode, record, baseline)
            code = 0
    except ReadError as error:
        record["error"] = str(error)
        code = 1
    except (KeyboardInterrupt, EOFError):
        record["error"] = "Cancelled or interrupted."
    except (ImportError, OSError, ValueError, RuntimeError):
        record["error"] = "Serial environment or connection failed."
    finally:
        print("No further requests. Switch off safely now.")
        record.update(
            utc_end=datetime.now(UTC).isoformat(),
            exit_code=code,
            state="complete" if code == 0 else "incomplete",
        )
        try:
            _finish(path, record)
        except OSError:
            print("Local session could not be finalized.")
            code = 2
            record.update(exit_code=code, state="incomplete")
    if "error" in record:
        print(record["error"])
    print("Experimental results. Verify before drawing conclusions.")
    if mode == "shadow" and code != 0:
        # Never render an incomplete shadow record, even when local storage fails.
        print(f"Shadow result unknown. Exit {code}.")
        if record["steps"]:
            step = record["steps"][-1]
            length = step.get("reply_length")
            suffix = f" ({length} bytes)" if length is not None else ""
            print(f"Last step: {step['read']}{suffix}")
        if code == 1 and record["provisional_results"].get("undecoded_shadow_payload"):
            print("Reply kept in the private record. Do not repeat the read.")
    else:
        print(json.dumps(record, indent=2))
    sample = record["provisional_results"].get("engine")
    if sample is not None:
        print(supply_summary(sample["supply_V"], sample["terminal15_V"]))
        print("Single DME sample at read time. Battery charge and starting reserve unknown.")
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "mode",
        choices=["saved", *LIVE_MODES],
        help="saved is offline. Other modes require a human and the cable.",
    )
    parser.add_argument("--port", type=preflight.com_port, help="FTDI COM port for live reads")
    args = parser.parse_args(argv)
    if args.mode == "saved":
        if args.port:
            parser.error("saved does not take a port")
        try:
            print(json.dumps(saved_ident(), indent=2))
        except ReadError as error:
            print(error)
            return 1
        except (OSError, ValueError, RuntimeError):
            print("Cannot validate the latest saved session.")
            return 2
        return 0
    if not args.port:
        parser.error("live reads require --port COMn")
    return live(args.mode, args.port)


if __name__ == "__main__":
    raise SystemExit(main())
