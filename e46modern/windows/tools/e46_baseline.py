"""Summarize private MS43 records offline. No port, file arguments or report files."""

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple

import e46_ms43 as reader
from e46_first_contact import checksum
from ms43_reads import FAULT_NAMES, UIF, ReadError, Results, fault_conditions, rejected_shadow_issue

CORE_MODES = ("check", "software", "assembly", "faults", "shadow")
OPTIONAL_STEPS = {
    "snapshot": (("VANOS", 16), ("TRIMS", 13)),
    "idle": (("SWITCHES", 10), ("IDLE", 30)),
    "oxygen": (("PRE1", 6), ("PRE2", 6), ("POST1", 6), ("POST2", 6)),
}
MODES = (*CORE_MODES, *OPTIONAL_STEPS, "ron")
VERSIONS = ("0.1.0", "0.2.0", "0.3.0", "0.4.0", "0.4.1", "0.4.2")
STAMP = "%Y%m%dT%H%M%S.%fZ"


def require(condition: bool) -> None:
    if not condition:
        raise ValueError("Inconsistent saved record")


def unique_fields(pairs: list[tuple[str, Any]]) -> Results:
    data = dict(pairs)
    require(len(data) == len(pairs))
    return data


def load(path: Path) -> Results:
    require(not path.is_symlink() and path.is_file() and path.resolve().parent == path.parent)
    with path.open("rb") as stream:
        raw = stream.read(32769)
    require(len(raw) <= 32768)
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields)
    if not isinstance(data, dict):
        raise ValueError("Invalid record")
    return data


def timestamp(value: str) -> datetime:
    time = datetime.fromisoformat(value)
    require(time.tzinfo == UTC and time <= datetime.now(UTC))
    return time


def number(value: Any, low: int, high: int) -> int:
    require(type(value) is int and low <= value <= high)
    return value


def since(data: Results, version: str) -> bool:
    return VERSIONS.index(data["version"]) >= VERSIONS.index(version)


def reading(value: Any, low: float, high: float) -> float:
    """Bounds follow the decoded field widths and rounding, not diagnostic limits."""
    require(type(value) in (float, int) and low <= value <= high)
    return float(value)


def engine_lines(engine: Results, rpm: int, version: str) -> list[str]:
    intake = reading(engine["intake_C"], -48, 143.25)
    oil = reading(engine["oil_C"], -48, 155)
    lines = [f"Intake {intake:.2f} C | oil {oil:.1f} C"]
    if version == "0.1.0":
        return lines
    outlet = reading(engine["coolant_outlet_C"], -48, 143.25)
    terminal = reading(engine["terminal15_V"], 0, 25.90)
    pressure = reading(engine["pressure_hPa"], 0, 5434.16)
    fan = reading(engine["fan_duty_pct"], 0, 99.61)
    lines.append(f"Coolant outlet {outlet:.2f} C | terminal 15 {terminal:.2f} V")
    lines.append(f"Pressure {pressure:.2f} hPa | fan duty {fan:.2f}%")
    angle = reading(engine["ignition_crank_deg"], -23.625, 72)
    injection = reading(engine["injection_bank1_ms"], 0, 349.5178)
    load = reading(engine["load_mg_stroke"], 0, 1389.342)
    nl2 = reading(engine["nl2_V"], 0, 5.09862)
    nl5 = reading(engine["nl5_V"], 0, 5.09862)
    if rpm:
        lines.extend(
            [
                f"Ignition {angle:+.3f} crank deg | injection B1 {injection:.4f} ms",
                f"Load {load:.4f} mg/stroke | NL2 {nl2:.5f} V | NL5 {nl5:.5f} V",
            ]
        )
    return lines


def snapshot_lines(results: Results, rpm: int) -> list[str]:
    cams = results["vanos_crank_degrees"]
    lines = []
    for side, low, high in (("intake", 60, 155.625), ("exhaust", -155.625, -60)):
        actual = reading(cams[side + "_actual"], low, high)
        target = reading(cams[side + "_target"], low, high)
        if rpm:
            lines.append(
                f"VANOS {side} (crank deg) | actual {actual:.3f} | target {target:.3f}"
                f" | actual - target {actual - target:+.3f}"
            )
    if not rpm:
        lines.append("VANOS comparison withheld at 0 RPM.")
    trims = results["adaptations"]
    a1, a2 = (reading(trims[f"additive_bank{bank}_ms"], -131.072, 131.068) for bank in (1, 2))
    m1, m2 = (reading(trims[f"multiplicative_bank{bank}_pct"], -50, 50.01) for bank in (1, 2))
    lines.extend(
        [
            f"Additive | B1 {a1:+.3f} ms | B2 {a2:+.3f} ms | B2 - B1 {a2 - a1:+.3f} ms",
            f"Multiplicative | B1 {m1:+.2f}% | B2 {m2:+.2f}%"
            f" | B2 - B1 {m2 - m1:+.2f} percentage points",
        ]
    )
    l1, l2 = (
        reading(results["engine"][f"lambda_integrator_bank{bank}_pct"], -50, 50) for bank in (1, 2)
    )
    if rpm:
        lines.append(f"Lambda integrators at engine check | B1 {l1:+.2f}% | B2 {l2:+.2f}%")
    return lines


def idle_lines(results: Results) -> list[str]:
    bits = results["switch_bits"]
    switches = []
    for key in ("clutch", "brake_light", "ac", "idle"):
        require(type(bits[key]) is bool)
        switches.append(f"{key} {'set' if bits[key] else 'clear'}")
    values = []
    for key in ("base", "drive", "ac"):
        value = reading(results["idle_adaptation_pct"][key], -50.004, 50.002)
        values.append(f"{key} {value:+.3f}%")
    return [
        "Switch flags (polarity unverified) | " + " | ".join(switches),
        "Idle adaptations | " + " | ".join(values),
    ]


def stationary_summary(mode: str, results: Results, rpm: int, volts: float) -> str:
    coolant = reading(results["engine"]["coolant_C"], -48, 143.25)
    lines = [f"Initial check {rpm} RPM | coolant {coolant:.2f} C | {volts:.2f} V"]
    if not rpm:
        lines.append("Engine off at check. No running assessment.")
    if mode == "snapshot":
        lines.extend(snapshot_lines(results, rpm))
    elif mode == "idle":
        lines.extend(idle_lines(results))
    else:
        require(mode == "oxygen")
        samples = results["sequential_oxygen_adc_V"]
        values = [
            f"{key} {reading(samples[key], 0, 4.995):.3f} V" for key, _ in OPTIONAL_STEPS["oxygen"]
        ]
        lines.extend(["Sequential ADC | " + " | ".join(values), "Switching cannot be assessed."])
    return "\n    ".join(lines)


def fault_hints(codes: set[int], shadow: bool) -> list[str]:
    if not codes:
        return []
    hints = ["Confirm code and status independently. Active status unknown."]
    if shadow:
        hints.append("Shadow memory only for this row. Check stored memory separately.")
    elif codes & {235, 236}:
        matched = ", ".join(str(code) for code in sorted(codes & {235, 236}))
        hints.append(f"{matched} | Check fault conditions and software against SI 11 01 03.")
    if codes & {202, 203, 227, 228, 235, 236}:
        hints.append("Compare both banks' additive and multiplicative adaptations separately.")
    if codes & {18, 19, 21, 65, 103, 104, 105, 106}:
        hints.append("Compare intake and exhaust VANOS actual and target at matching RPM.")
    if codes & {83, 244}:
        hints.append("Cross-check crankshaft timing faults with the workshop report.")
    if codes & {38, 204, 211}:
        hints.append("Compare switch flags and idle adaptations with recorded conditions.")
    return hints


CONDITION_LABELS = {
    "speed_rpm": "speed {:.0f} RPM",
    "engine_state_raw": "engine state {:.0f} (raw)",
    "oil_C": "oil {:.1f} C",
    "intake_C": "intake {:.1f} C",
    "supply_V": "supply {:.2f} V",
    "coolant_C": "coolant {:.2f} C",
    "coolant_outlet_C": "coolant outlet {:.2f} C",
    "air_mg_stroke": "air mass {:.2f} mg/stroke",
    "air_kg_h": "air flow {:.2f} kg/h",
    "throttle_deg": "throttle {:.2f} deg TPS",
    "pedal_deg": "pedal {:.2f} deg TPS",
    "idle_pct": "idle valve {:.2f} %",
    "precat_ohm": "pre-cat resistance {:.0f} ohm",
    "precat_V": "pre-cat voltage {:.3f} V",
    "precat_min_V": "pre-cat min {:.3f} V",
    "precat_max_V": "pre-cat max {:.3f} V",
    "cat_diag": "CAT_DIAG {:.2f}",
    "cycle_ratio": "VLS cycle ratio {:.4f}",
    "lambda_mean_pct": "LAM_MV {:.2f} %",
    "n_tol_rpm": "N_32_TOL {:.0f} RPM",
    "maf_tol_mg_stroke": "MAF_TOL {:.2f} mg/stroke",
    "maf_bol_mg_stroke": "MAF_BOL {:.2f} mg/stroke",
    "intake_raw_deg": "intake cam raw {:.2f} crank deg",
    "intake_ref_deg": "intake cam ref {:.2f} crank deg",
    "intake_actual_deg": "intake cam actual {:.2f} crank deg",
    "intake_target_deg": "intake cam target {:.2f} crank deg",
    "exhaust_raw_deg": "exhaust cam raw {:.2f} crank deg",
    "exhaust_ref_deg": "exhaust cam ref {:.2f} crank deg",
    "exhaust_actual_deg": "exhaust cam actual {:.2f} crank deg",
    "exhaust_target_deg": "exhaust cam target {:.2f} crank deg",
}


class FaultDetails(NamedTuple):
    frequency: int
    logistic: int
    hours: float
    conditions: dict[str, float]


def fault_details(entry: Results) -> FaultDetails:
    """Validate the provisional fields that version 0.4.0 keeps from each ten-byte entry."""
    raw = entry["condition_bytes"]
    require(isinstance(raw, list) and len(raw) == 4)
    hours = reading(entry["operating_hours"], 0, 6553.5)
    require(round(hours, 1) == hours)
    return FaultDetails(
        number(entry["frequency"], 0, 255),
        number(entry["logistic_counter"], 0, 255),
        hours,
        fault_conditions(entry["code"], [number(value, 0, 255) for value in raw]),
    )


def fault_age(hours: float, results: Results) -> float | None:
    """Hours before the read, only if the entry lies between the last clear and now."""
    last, now, delta = operating_hours(results)
    return round(now - hours, 1) if delta is not None and last <= hours <= now else None


def operating_hours(results: Results) -> tuple[float, float, float | None]:
    counters = results["provisional_operating_hours"]
    last, now = (reading(counters[key], 0, 6553.5) for key in ("last_clear", "now"))
    require(round(last, 1) == last and round(now, 1) == now)
    # Do not assume rollover or that a boundary value represents a real observation.
    delta = round(now - last, 1) if 0 < last <= now < 6553.5 else None
    return last, now, delta


def detail_lines(entry: Results, results: Results, shadow: bool) -> list[str]:
    details = fault_details(entry)
    line = f"  Frequency {details.frequency} | logistic counter {details.logistic}"
    line += f" | recorded at {details.hours:.1f} h"
    if not shadow:
        age = fault_age(details.hours, results)
        line += (
            " (cannot confirm against operating hours, field unverified)"
            if age is None
            else f" ({age:.1f} h before this read)"
        )
    values = [CONDITION_LABELS[name].format(value) for name, value in details.conditions.items()]
    return [line, *(["  Conditions | " + " | ".join(values)] if values else [])]


def fault_summary(
    results: Results, shadow: bool, detailed: bool, expected: list[tuple[str, int]]
) -> tuple[str, set[int]]:
    if shadow:
        require({"shadow_issue", "undecoded_shadow_payload", "shadow_checksum"}.isdisjoint(results))
        entries = results["provisional_shadow_entries"]
        count = len(entries)
        expected.append(("SHADOW", 5 + 10 * count))
    else:
        expected.append(("FAULT_COUNT", 9))
        count = number(results["stored_count"], 0, 25)
        entries = results.get("provisional_stored_entries", [])
        if count:
            prefix = {"entries-only": 0, "count-prefixed": 1}[results["entry_layout"]]
            expected.append(("STORED", 4 + prefix + 10 * count))
    require(isinstance(entries, list) and len(entries) == count <= 25)
    codes: list[int] = []
    labels: list[str] = []
    for entry in entries:
        code = number(entry["code"], 1, 255)
        require(entry["hex"] == f"0x{code:02X}")
        codes.append(code)
        labels.append(f"{code} (0x{code:02X}) {FAULT_NAMES.get(code, 'unmapped')}")
        if detailed:
            labels.extend(detail_lines(entry, results, shadow))
    line = f"{count} reported" + (" | " + "\n    ".join(labels) if labels else "")
    unique = set(codes)
    return "\n    ".join([line, *fault_hints(unique, shadow)]), unique


def check_steps(steps: Any, expected: list[tuple[str, int]]) -> None:
    require(isinstance(steps, list) and len(steps) == len(expected))
    for step, (name, length) in zip(steps, expected, strict=True):
        require(step["read"] == name and step["validated"] is True)
        number(step["reply_length"], length, length)


class ShadowFailure(NamedTuple):
    issue: str
    length: int
    saved: bool


def shadow_failure(data: Results, ident: Results) -> ShadowFailure | None:
    """Return only a validated failure category, frame length and whether the reply was kept."""
    if data.get("mode") != "shadow" or data.get("state") != "incomplete":
        return None
    try:
        require(data["version"] in VERSIONS)
        number(data["exit_code"], 1, 1)
        require(timestamp(data["utc_end"]) >= timestamp(data["utc_start"]))
        results = data["provisional_results"]
        require(results["ident"] == ident and "provisional_shadow_entries" not in results)
        steps = data["steps"]
        length = number(steps[2]["reply_length"], 4, 255)
        check_steps(steps, [("IDENT", 46), ("ENGINE", 45), ("SHADOW", length)])
        if since(data, "0.4.0"):
            payload = bytes.fromhex(results["undecoded_shadow_payload"])
            require(len(payload) == length - 4)
            if since(data, "0.4.2"):
                check = number(results["shadow_checksum"], 0, 255)
                # Only a validated DME success reply reaches the shadow decoder.
                require(checksum(bytes([0x12, length, 0xA0]) + payload) == check)
                require(voltage_sample(data, ident, timestamp(data["utc_start"])) is not None)
                reading(results["engine"]["supply_V"], 12, 15)
            else:
                require("shadow_checksum" not in results)
            issue = rejected_shadow_issue(payload)
            if issue is None or issue != results.get("shadow_issue"):
                return None
            return ShadowFailure(issue, length, bool(payload))
        if length >= 5 and (length - 5) % 10:
            return ShadowFailure("unsupported_length", length, False)
        if since(data, "0.3.0"):
            issue = results.get("shadow_issue")
            if (
                (issue == "missing_prefix" and length == 4)
                or (issue == "count_mismatch" and length >= 5)
                or (issue == "invalid_location" and length >= 15)
            ):
                return ShadowFailure(issue, length, False)
    except (ValueError, TypeError, LookupError, OverflowError):
        return None
    return None


def incomplete_summary(data: Results, ident: Results) -> str:
    failure = shadow_failure(data, ident)
    if failure is None:
        return "Incomplete or failed. Result unknown."
    reason = {
        "missing_prefix": "missing count",
        "unsupported_length": "cannot fit the expected layout",
        "count_mismatch": "count and page disagree",
        "invalid_location": "invalid fault location",
    }[failure.issue]
    line = f"Recorded reply ({failure.length} bytes) | {reason}. Shadow fault count unknown."
    if failure.saved:
        line += (
            "\n    Reply kept in the private record for offline decoding. Do not repeat the read."
        )
    return line


def summarize(data: Results, ident: Results) -> tuple[str, set[int]]:
    """Return safe display text and the validated unique codes for fault reads."""
    require(data["state"] == "complete" and data["version"] in VERSIONS and "error" not in data)
    number(data["exit_code"], 0, 0)
    results = data["provisional_results"]
    require(results["ident"] == ident)
    engine = results["engine"]
    mode = data["mode"]
    rpm = number(engine["rpm"], 0, 1200)
    require(rpm == 0 or (mode in OPTIONAL_STEPS and rpm >= 500))
    number(engine["speed_kmh"], 0, 0)
    volts = reading(engine["supply_V"], 12, 15)
    steps = data["steps"]
    expected = [("IDENT", 46), ("ENGINE", 45)]
    codes: set[int] = set()
    if mode == "check":
        coolant = reading(engine["coolant_C"], -48, 143.25)
        line = f"{volts:.2f} V, 0 RPM, 0 km/h | coolant {coolant:.2f} C"
    elif mode == "ron":
        require(data["version"] != "0.1.0")
        factor = reading(results["ron_factor"], 0, 1.000064)
        expected.append(("RON", 6))
        line = (
            f"RON factor {factor:.6f} | unitless, unverified | engine off"
            "\n    Adaptation only. Outdoor temperature matters. No fuel grade inferred."
        )
    elif mode == "software":
        program = results["program_version"]
        calibration = results["calibration_version"]
        require(bool(re.fullmatch(r"MS4300[0-9]{2}", program)) and program == calibration)
        require(bool(re.fullmatch(r"[A-Za-z0-9_-]{8}", results["dataset"])))
        expected.extend([("CALIBRATION", 10), ("PROGRAM", 10), ("DATASET", 12)])
        line = f"Program {program} | calibration {calibration}"
    elif mode == "assembly":
        slot = number(results["referenced_slot"], 1, len(UIF))
        history = results["records_newest_first"]
        require(isinstance(history, list) and len(history) == slot)
        expected.append(("REFERENCES", number(steps[2]["reply_length"], 67, 255)))
        for index, row in enumerate(history):
            number(row["slot"], slot - index, slot - index)
            number(row["assembly_candidate"], 1_000_000, 9_999_999)
            number(row["software_number"], 1_000_000, 9_999_999)
            expected.append((UIF[slot - index - 1].name, 18))
        referenced = history[0]
        candidate = referenced["assembly_candidate"]
        details = [
            f"ZUSB candidate {candidate} (UIF slot {slot}, unconfirmed)",
            f"UIF software number {referenced['software_number']} (unconfirmed)",
        ]
        # Only the historical ZB documented in docs/vehicle/ms43-factory-update.md.
        # The public list contains no mapping from SOFT or program to assembly.
        if candidate == 7_512_206:
            details.append("ZUSB candidate appears in the July 2007 MS43 history.")
        details.append("Pairing unverified. Confirm current ZUSB independently.")
        line = "\n    ".join(details)
    elif mode in OPTIONAL_STEPS:
        expected.extend(OPTIONAL_STEPS[mode])
        line = stationary_summary(mode, results, rpm, volts)
    else:
        require(mode in ("faults", "shadow"))
        detailed = since(data, "0.4.0")
        line, codes = fault_summary(results, mode == "shadow", detailed, expected)
        if mode == "faults" and since(data, "0.3.0"):
            last, now, delta = operating_hours(results)
            difference = "unavailable" if delta is None else f"{delta:.1f} h"
            line += (
                f"\n    Operating hours (provisional) | at last clear {last:.1f} h"
                f" | now {now:.1f} h | difference {difference}"
            )

    check_steps(steps, expected)
    if mode in ("check", "ron", "snapshot"):
        line += "\n    " + "\n    ".join(engine_lines(engine, rpm, data["version"]))
    return line, codes


def comparison(
    previous: tuple[datetime, Results] | None,
    ident: Results,
    when: datetime,
    data: Results,
    current: set[int],
) -> str:
    is_ron = data["mode"] == "ron"
    label = "RON" if is_ron else "Stored"
    if previous is None:
        return f"No earlier {'RON' if is_ron else 'stored'} attempt since IDENT."
    start, prior = previous
    try:
        require(prior["mode"] == data["mode"] and start <= timestamp(prior["utc_end"]) < when)
        _, earlier = summarize(prior, ident)
    except (ValueError, TypeError, LookupError, OverflowError):
        return f"{label} comparison unavailable. Check the preceding attempt and timestamps."

    if is_ron:
        before = prior["provisional_results"]["ron_factor"]
        delta = data["provisional_results"]["ron_factor"] - before
        return (
            f"Previous RON factor {before:.6f} at {start:%Y-%m-%d %H:%M:%S} UTC"
            f" | latest minus previous {delta:+.6f}"
        )

    def display(codes: set[int]) -> str:
        return ", ".join(f"{code} (0x{code:02X})" for code in sorted(codes)) or "none"

    return "\n    ".join(
        [
            f"Previous stored read {start:%Y-%m-%d %H:%M:%S} UTC | Unique codes",
            f"Both | {display(earlier & current)}",
            f"Previous only | {display(earlier - current)}",
            f"Latest only | {display(current - earlier)}",
            "Cannot infer recurrence, active status or repair from these two reads.",
        ]
    )


def voltage_sample(
    data: Results, ident: Results, start: datetime
) -> tuple[float, float | None] | None:
    """Validate the ENGINE step independently of a later failed mode-specific read."""
    require(data["version"] in VERSIONS)
    require(timestamp(data["utc_end"]) >= start)
    if data["state"] == "complete":
        summarize(data, ident)
    else:
        require(data["state"] == "incomplete")
        number(data["exit_code"], 1, 2)
        require(data["mode"] != "ron" or data["version"] != "0.1.0")
    check_steps(data["steps"][:2], [("IDENT", 46), ("ENGINE", 45)])
    results = data["provisional_results"]
    require(results["ident"] == ident)
    engine = results["engine"]
    number(engine["speed_kmh"], 0, 0)
    if number(engine["rpm"], 0, 65535):
        return None
    terminal = None
    if data["version"] != "0.1.0":
        terminal = reading(engine["terminal15_V"], 0, 25.90)
    return reading(engine["supply_V"], 0, 25.90), terminal


def battery_report(
    attempts: list[tuple[datetime, Results]], ident: Results
) -> tuple[list[str], int]:
    lines = ["MS43 | Saved DME supply | Attempt start UTC | Engine-off samples only"]
    if not attempts:
        return [*lines, "No attempt since IDENT."], 1
    when, data = attempts[0]
    incomplete = data.get("state") == "incomplete"
    try:
        sample = voltage_sample(data, ident, when)
    except (ValueError, TypeError, LookupError, OverflowError):
        if incomplete:
            return [*lines, "Latest attempt incomplete. No validated engine-off sample."], 1
        raise
    if sample is None:
        return [*lines, "Latest attempt recorded nonzero RPM. No engine-off sample."], 1
    volts, terminal = sample
    lines.append(f"{when:%Y-%m-%d %H:%M:%S}  {data['mode']} ({data['state']})")
    lines.append(reader.supply_summary(volts, terminal))
    if len(attempts) == 2 and 12 <= volts <= 15:
        start, prior = attempts[1]
        try:
            require(start.date() == when.date() and timestamp(prior["utc_end"]) < when)
            earlier = voltage_sample(prior, ident, start)
            if earlier is None or not 12 <= earlier[0] <= 15:
                raise ValueError("No comparable voltage")
            before, _ = earlier
        except (ValueError, TypeError, LookupError, OverflowError):
            lines.append("Previous attempt unavailable for comparison.")
        else:
            lines.append(
                f"Previous {start:%H:%M:%S} {prior['mode']} ({prior['state']}) {before:.2f} V"
                f" | Supply change {volts - before:+.2f} V"
            )
    lines.append("Loads and external support may differ. Charge and starting reserve unknown.")
    return lines, int(incomplete)


type Attempt = tuple[datetime, Results]


class History(NamedTuple):
    contact: datetime
    ident: Results
    latest: dict[str, Attempt]
    previous: dict[str, Attempt]
    recent: list[Attempt]


def history(*, battery: bool = False) -> History | None:
    folder = reader.sessions()
    files: dict[datetime, Path] = {}
    contact = None
    for path in folder.iterdir() if folder.exists() else ():
        if not path.name.endswith(("-e46_first_contact.json", "-e46_ms43.json")):
            continue
        stamp, suffix = path.name.split("-", 1)
        require(suffix in ("e46_first_contact.json", "e46_ms43.json"))
        when = datetime.strptime(stamp, STAMP).replace(tzinfo=UTC)
        require(when.strftime(STAMP) == stamp and when <= datetime.now(UTC) and when not in files)
        files[when] = path
        if suffix == "e46_first_contact.json" and (contact is None or when > contact):
            contact = when
    if contact is None:
        return None

    first = load(files[contact])
    ident = reader.validate_saved_ident(first)["ident"]
    require("error" not in first)
    number(first["exit_code"], 0, 0)
    end = timestamp(first["utc_end"])
    require(timestamp(first["utc_start"]) <= contact <= end)
    latest: dict[str, tuple[datetime, Results]] = {}
    previous: dict[str, tuple[datetime, Results]] = {}
    recent: list[tuple[datetime, Results]] = []
    for when, path in sorted(files.items(), reverse=True):
        if when <= contact:
            break
        data = load(path)
        require(when > end and data["tool"] == reader.TOOL and timestamp(data["utc_start"]) == when)
        mode = data["mode"]
        require(mode in MODES)
        if battery:
            recent.append((when, data))
            if len(recent) == 2:
                break
            continue
        if mode in ("faults", "ron") and mode in latest:
            previous.setdefault(mode, (when, data))
        latest.setdefault(mode, (when, data))

    return History(contact, ident, latest, previous, recent)


def shadow_layout(records: History) -> tuple[list[str], int]:
    """Test fixed framing hypotheses locally, without interpreting a single fault entry."""
    lines = ["MS43 | Offline shadow layout | Latest attempt since IDENT | UTC"]
    if "shadow" not in records.latest:
        return [*lines, "No shadow attempt. Layout not evaluated."], 1
    when, data = records.latest["shadow"]
    lines.append(f"{when:%Y-%m-%d %H:%M:%S}")
    if data.get("state") == "complete":
        require(timestamp(data["utc_end"]) >= when)
        summarize(data, records.ident)
        return [*lines, "Standard layout accepted. See the provisional baseline."], 0

    failure = shadow_failure(data, records.ident)
    if failure is None:
        return [*lines, "No validated rejection. Layout not evaluated. Result unknown."], 1
    lines.append(incomplete_summary(data, records.ident))
    if not failure.saved or not since(data, "0.4.2"):
        return [*lines, "No recheckable payload and checksum. Layout not evaluated."], 1
    if failure.issue != "unsupported_length":
        return [*lines, "Other rejection reason. Alternative layouts not evaluated."], 1

    payload = bytes.fromhex(data["provisional_results"]["undecoded_shadow_payload"])
    lines.append("Saved frame checksum matches. Hypotheses only. No fault entries decoded.")
    # Width includes the hypothetical count byte and any additional header bytes.
    # Test competing explanations of the same length, without interpreting the header.
    for width, stride in ((1, 11), (6, 10), (2, 9)):
        fits = payload[0] > 0 and len(payload) == width + stride * payload[0]
        verdict = "fits" if fits else "does not fit"
        lines.append(f"Count first | header {width} + entries of {stride} bytes | {verdict}")
    lines.append("A fit cannot establish the layout, fault count or contents.")
    return lines, 1


def report(*, battery: bool = False, layout: bool = False) -> tuple[list[str], int]:
    records = history(battery=battery)
    if records is None:
        return ["No local first-contact record. MS43 baseline unavailable."], 1
    if layout:
        return shadow_layout(records)
    contact, ident, latest, previous, recent = records
    if battery:
        return battery_report(recent, ident)
    lines = [
        "MS43 | Offline history | UTC | Provisional values",
        f"{contact:%Y-%m-%d %H:%M:%S}  IDENT     BMW basic part {ident['bmw_part']}",
        "Latest attempts since IDENT. Matching indexes cannot prove the same car or visit.",
    ]
    if any(when.date() != contact.date() for when, _ in latest.values()):
        lines.append("Multiple UTC dates. Check for intervening repairs or a different visit.")
    status = 0
    for mode in MODES:
        if mode == "snapshot":
            lines.append("Optional stationary samples | Separate runs, each with its own check")
            lines.append("Single readings cannot establish response over time or component health.")
        if mode not in latest:
            lines.append(f"{'':19}  {mode:8}  No record since IDENT")
            if mode in CORE_MODES:
                status = 1
            continue
        when, data = latest[mode]
        if data.get("state") != "complete":
            line = incomplete_summary(data, ident)
            status = 1
        else:
            require(timestamp(data["utc_end"]) >= when)
            line, codes = summarize(data, ident)
            if mode in ("faults", "ron"):
                line += "\n    " + comparison(previous.get(mode), ident, when, data, codes)
        lines.append(f"{when:%Y-%m-%d %H:%M:%S}  {mode:8}  {line}")
    lines.append("Verify readings independently. Factory update applicability remains unknown.")
    return lines, status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--battery", action="store_true", help="Review saved DME supply only.")
    group.add_argument("--shadow-layout", action="store_true", help="Check saved framing only.")
    args = parser.parse_args(argv)
    try:
        lines, status = report(battery=args.battery, layout=args.shadow_layout)
    except ReadError:
        print("Latest first contact failed validation. No baseline shown.")
        return 1
    except (OSError, ValueError, TypeError, LookupError, RuntimeError, OverflowError):
        print("Cannot validate local records. No baseline shown. Review privately.")
        return 2
    print("\n".join(lines))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
