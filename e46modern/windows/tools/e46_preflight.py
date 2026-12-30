# /// script
# requires-python = ">=3.13"
# dependencies = ["pyserial==3.5"]
# ///
"""Inspect serial ports and FTDI settings. This tool transmits no bytes."""

import argparse
import json
import logging
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

TOOL = "e46_preflight"
VERSION = "0.0.1"
LOG = logging.getLogger(TOOL)
CHECKLIST = (
    "For this 2001 E46, the switch must bridge OBD pins 7 and 8: verify with a "
    "multimeter, cable unplugged from both car and PC.",
    "Never move the switch while plugged into the car.",
    "Connect battery charger/support for any session longer than a few minutes.",
    "First contact: ignition position II, engine off; laptop on mains power.",
)
LATENCY_NOTE = (
    "FTDI latency: 16 ms is the default; 1 ms is the community value for BMW's EDIABAS; "
    "our own DS2 tools tolerate 16 ms. Registry access is read-only."
)
MODEM_NOTE = (
    "On K+DCAN cables DSR typically reflects ignition (clamp 15), only with the cable "
    "in the car. Empty status lines with the cable on the desk are normal. "
    "Windows serial ports are exclusive."
)


def com_number(device: str) -> int | None:
    match = re.fullmatch(r"COM([1-9][0-9]*)", device, re.IGNORECASE)
    return int(match[1]) if match else None


def com_port(value: str) -> str:
    if com_number(value) is None:
        raise argparse.ArgumentTypeError("port must be COM followed by a positive number")
    return value.upper()


def is_ftdi_candidate(port: Any) -> bool:
    return port.vid == 0x0403 and port.pid == 0x6001


def counterfeit_indicators(port: Any) -> list[str]:
    if port.vid != 0x0403:
        return []
    warnings = []
    if port.pid == 0x0000:
        warnings.append("FTDI PID 0x0000: possible counterfeit/defect indicator")
    serial_number = (port.serial_number or "").strip()
    if serial_number.upper() == "A50285BI":
        warnings.append("Serial A50285BI: possible counterfeit/defect indicator")
    if not serial_number or set(serial_number) == {"0"}:
        warnings.append("Empty or all-zero serial number: possible counterfeit/defect indicator")
    return warnings


def describe_port(port: Any) -> dict[str, Any]:
    number = com_number(port.device)
    return {
        "port": port.device,
        "description": port.description,
        "vid": port.vid,
        "pid": port.pid,
        "serial_number": port.serial_number,
        "ftdi_candidate": is_ftdi_candidate(port),
        "indicators": counterfeit_indicators(port),
        "com_number": number,
        "legacy_com_warning": number is not None and number > 9,
    }


def registry_instance_matches(instance: str, serial_number: str) -> bool:
    # FTDI appends an interface suffix (normally A) to the USB serial number.
    if not serial_number:
        return False
    return bool(
        re.fullmatch(
            r"VID_0403\+PID_6001\+" + re.escape(serial_number) + r"[AB]?",
            instance,
            re.IGNORECASE,
        )
    )


def read_latency(serial_number: str, registry: Any = None) -> dict[str, Any]:
    """Read only; optional registry injection allows hardware-free WSL tests."""
    if registry is None:
        if sys.platform != "win32":
            return {"state": "Windows registry unavailable"}
        import winreg

        registry = winreg
    results = []
    try:
        with registry.OpenKey(
            registry.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Enum\FTDIBUS",
            0,
            registry.KEY_READ,
        ) as root:
            count = registry.QueryInfoKey(root)[0]
            for index in range(count):
                instance = registry.EnumKey(root, index)
                if not registry_instance_matches(instance, serial_number):
                    continue
                try:
                    with registry.OpenKey(
                        root,
                        instance + r"\0000\Device Parameters",
                        0,
                        registry.KEY_READ,
                    ) as params:
                        results.append(
                            {
                                "latency_ms": registry.QueryValueEx(params, "LatencyTimer")[0],
                                "port_name": registry.QueryValueEx(params, "PortName")[0],
                            }
                        )
                except PermissionError:
                    results.append({"state": "registry access denied"})
                except OSError:
                    results.append({"state": "registry values unavailable"})
    except PermissionError:
        return {"state": "registry access denied"}
    except OSError:
        return {"state": "registry unavailable"}
    return {"state": "matched" if results else "no matching registry instance", "entries": results}


def enumerate_ports() -> list[Any]:
    from serial.tools import list_ports

    return list(list_ports.comports())


def read_modem_lines(port: str) -> dict[str, bool]:
    import serial

    ser = serial.Serial()
    try:
        ser.port = port
        ser.baudrate = 9600
        ser.bytesize = serial.EIGHTBITS
        ser.parity = serial.PARITY_EVEN
        ser.stopbits = serial.STOPBITS_ONE
        ser.timeout = 0.5
        ser.xonxoff = False
        ser.rtscts = False
        ser.dsrdtr = False
        ser.dtr = False
        ser.rts = False
        ser.open()
        return {"DSR": bool(ser.dsr), "RI": bool(ser.ri), "CTS": bool(ser.cts), "CD": bool(ser.cd)}
    finally:
        ser.close()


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--open-port", type=com_port, metavar="COMn", help="read modem lines once")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    record: dict[str, Any] = {
        "tool": TOOL,
        "version": VERSION,
        "utc_start": datetime.now(UTC).isoformat(),
        "utc_end": None,
        "open_port": args.open_port,
        "ports": [],
        "bytes_sent": "",
    }
    try:
        path = session_path()
        save_record(path, record)
    except OSError:
        LOG.error("Cannot create a session record under %LOCALAPPDATA%\\e46modern\\sessions")
        return 2

    code = 2
    try:
        if sys.platform != "win32":
            record["error"] = "Hardware inspection requires native Windows"
        else:
            ports = enumerate_ports()
            record["ports"] = [describe_port(port) for port in ports]
            LOG.info("Counterfeit/defect warnings are indicators only, never proof.")
            LOG.info("%s", LATENCY_NOTE)
            for report in record["ports"]:
                LOG.info("Port: %s", json.dumps(report))
                for warning in report["indicators"]:
                    LOG.warning("%s", warning)
                if report["legacy_com_warning"]:
                    LOG.warning(
                        "%s is above COM9: legacy tools need COM1-COM9; "
                        "informational for our own tools.",
                        report["port"],
                    )
                if report["ftdi_candidate"]:
                    report["registry"] = read_latency(report["serial_number"] or "")
                    LOG.info("FTDI candidate %s: %s", report["port"], report["registry"])
            code = 0 if any(is_ftdi_candidate(port) for port in ports) else 1
            if code == 1:
                LOG.warning("no FTDI device found")
            if args.open_port:
                LOG.info("%s", MODEM_NOTE)
                record["modem_lines"] = read_modem_lines(args.open_port)
                LOG.info("Modem lines: %s", record["modem_lines"])
    except (OSError, ImportError):
        record["error"] = "Serial environment error: port busy, unavailable, or disconnected"
        code = 2
    except KeyboardInterrupt:
        record["error"] = "Interrupted"
        code = 2
    finally:
        record["utc_end"] = datetime.now(UTC).isoformat()
        record["exit_code"] = code
        if "error" in record:
            LOG.error("%s", record["error"])
        try:
            save_record(path, record)
            LOG.info("Session record saved under %LOCALAPPDATA%\\e46modern\\sessions")
        except OSError:
            LOG.error("Could not finalize the session record")
            code = 2
        for item in CHECKLIST:
            LOG.info("Checklist: %s", item)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
