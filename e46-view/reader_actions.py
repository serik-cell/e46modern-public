"""Fixed Windows read plans for the human operator. No serial I/O or prompt handling here."""

import csv
import hashlib
import json
import os
import re
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

PLANS = ("check", "faults", "shadow", "ron", "assembly", "software", "snapshot", "idle", "oxygen")
REPORTS = ("baseline", "battery", "layout")
# Sorted relative paths and file digests from the pinned pyserial 3.5 wheel.
SERIAL_DIGEST = "fa0cd41c47d5aeeb08a20324bfc28c652595a8e48e9a32755256f706cf2d1d46"


def require(condition):
    if not condition:
        raise ValueError("Invalid reader state")


def verify_serial(lib):
    digest = hashlib.sha256()
    for path in sorted((lib / "serial").rglob("*.py"), key=lambda p: p.as_posix()):
        require(path.resolve() == path)
        digest.update(path.relative_to(lib).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    require(digest.hexdigest() == SERIAL_DIGEST)


def load_reader(base, cable):
    tools = Path(Path(__file__).with_name("tools.txt").read_text(encoding="utf-8").strip())
    require(tools.is_absolute())
    with (base / "verification.csv").open(encoding="utf-8-sig", newline="") as stream:
        items = list(csv.DictReader(stream))
    for name in (
        "e46_ms43.py",
        "e46_baseline.py",
        "e46_first_contact.py",
        "ms43_reads.py",
        "e46_preflight.py",
    ):
        (expected,) = [row["SHA256"] for row in items if row["File"] == name]
        require(hashlib.sha256((tools / name).read_bytes()).hexdigest().upper() == expected)
    if cable:
        lib = base / "pylib"
        verify_serial(lib)
        sys.path.append(str(lib))
    sys.path.append(str(tools))
    import e46_baseline

    require(set(e46_baseline.reader.LIVE_MODES) == set(PLANS))
    return e46_baseline


def candidates(preflight):
    """Enumerate only. Return no hardware serial number or descriptive free text."""
    ports = {}
    for item in preflight.enumerate_ports():
        if not preflight.is_ftdi_candidate(item) or preflight.counterfeit_indicators(item):
            continue
        port = item.device.upper()
        require(re.fullmatch(r"COM[1-9][0-9]{0,3}", port) and port not in ports)
        key = (port, item.vid, item.pid, item.serial_number, item.location)
        ports[port] = hashlib.sha256(json.dumps(key).encode()).hexdigest()
    return ports


def plan_args(args):
    mode, port, device, check = args
    require(mode in PLANS and re.fullmatch(r"COM[1-9][0-9]{0,3}", port))
    require(re.fullmatch("[a-f0-9]{64}", device))
    require(check == "initial" if mode == "check" else re.fullmatch(r"[0-9]{20}", check))
    return mode, port, device, check


def validate_context(b, mode, port, device, check):
    current = b.history()
    require(current is not None)
    if mode != "check":
        when, data = current.latest["check"]
        require(when.strftime("%Y%m%d%H%M%S%f") == check and data["port"] == port)
        require(b.timestamp(data["utc_end"]) >= when)
        b.summarize(data, current.ident)
    if mode == "shadow" and "shadow" in current.latest:
        _, previous = current.latest["shadow"]
        require("undecoded_shadow_payload" not in previous["provisional_results"])
    require(candidates(b.reader.preflight).get(port) == device)


@contextmanager
def exclusive(base):
    # The OS releases this lock if the human closes the console.
    import msvcrt

    with (base / "dashboard-reader.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def operator(base, args):
    require(sys.stdin.isatty() and sys.stdout.isatty())
    mode, port, device, check = plan_args(args)
    with exclusive(base):
        b = load_reader(base, True)
        validate_context(b, mode, port, device, check)
        started = datetime.now(UTC)
        print(f"E46modern   /   MS43   /   {port}   /   {mode}")
        print("Följ läsarens instruktioner. Avbryt med Ctrl+C vid osäkerhet.")
        # Only the existing reader can ask for confirmation, check the cable and open it.
        status = b.reader.main([mode, "--port", port])
        if status:
            return status
        history = b.history()
        when, data = history.latest[mode]
        require(started <= when <= b.timestamp(data["utc_end"]) and data["port"] == port)
        b.summarize(data, history.ident)
        return 0


def main(args):
    base = Path(os.environ["LOCALAPPDATA"]) / "e46modern"
    require(base.is_absolute() and sys.platform == "win32")
    if args == ["selftest"]:
        b = load_reader(base, True)
        reader = b.reader
        reader.ident.check_ident_constant()
        require(all(all(reader.ident.validate_frame(step.value).values()) for step in reader.Read))
        lines = [
            f"MS43 {reader.VERSION}   ·   Läsarfiler och pyserial 3.5 verifierade.",
            f"{len(PLANS)} läsplaner. Samtliga fasta frågeramar klarade kontrollen.",
            "Ingen port öppnades. Kabelns funktion och bilen är oprövade i detta test.",
        ]
        print(json.dumps({"lines": lines, "status": 0}, ensure_ascii=True))
        return 0
    if args == ["ports"]:
        b = load_reader(base, True)
        print(json.dumps(candidates(b.reader.preflight)))
        return 0
    if len(args) == 1 and args[0] in REPORTS:
        b = load_reader(base, False)
        lines, status = b.report(battery=args[0] == "battery", layout=args[0] == "layout")
        print(json.dumps({"lines": lines, "status": status}, ensure_ascii=True))
        return 0
    if len(args) == 5 and args[0] == "operator":
        try:
            code = operator(base, args[1:])
        except (Exception, KeyboardInterrupt):
            print("Avbrutet eller ej verifierat. Kontrollera kabel, loggar och läsare.")
            code = 2
        print("Stäng av tändningen säkert. Kontrollera resultatet innan du fortsätter.")
        if sys.stdin.isatty():
            input("Tryck Enter för att återgå till Tester.")
        return code
    return 2


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except (Exception, KeyboardInterrupt):
        raise SystemExit(2) from None
