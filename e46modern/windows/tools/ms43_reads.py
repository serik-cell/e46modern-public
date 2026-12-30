"""Fixed MS43 read plans and provisional decoders. No serial or filesystem access.

Offsets are zero-based, including the three DS2 header bytes unless specified.
See docs/vehicle/ms43-reader.md for the source, limits and validation status.
"""

import re
from collections.abc import Callable
from enum import Enum, unique
from typing import Any


class ReadError(Exception):
    """Only non-sensitive, operator-facing messages belong here."""


@unique
class Read(Enum):
    """The entire transmission vocabulary, including fixed XOR bytes."""

    IDENT = bytes.fromhex("12 04 00 16")
    CALIBRATION = bytes.fromhex("12 09 06 00 07 00 42 06 5E")
    PROGRAM = bytes.fromhex("12 09 06 00 0E FF BA 06 50")
    DATASET = bytes.fromhex("12 09 06 00 07 00 00 08 12")
    REFERENCES = bytes.fromhex("12 04 0D 1B")
    # UIF slots, only bytes 16..29. Excludes VIN, date and tester details.
    UIF01 = bytes.fromhex("12 09 06 00 00 3C 50 0E 7F")
    UIF02 = bytes.fromhex("12 09 06 00 00 3C 7E 0E 51")
    UIF03 = bytes.fromhex("12 09 06 00 00 3C AC 0E 83")
    UIF04 = bytes.fromhex("12 09 06 00 00 3C DA 0E F5")
    UIF05 = bytes.fromhex("12 09 06 00 00 3D 08 0E 26")
    UIF06 = bytes.fromhex("12 09 06 00 00 3D 36 0E 18")
    UIF07 = bytes.fromhex("12 09 06 00 00 3D 64 0E 4A")
    UIF08 = bytes.fromhex("12 09 06 00 00 3D 92 0E BC")
    UIF09 = bytes.fromhex("12 09 06 00 00 3D C0 0E EE")
    UIF10 = bytes.fromhex("12 09 06 00 00 3D EE 0E C0")
    UIF11 = bytes.fromhex("12 09 06 00 00 3E 1C 0E 31")
    UIF12 = bytes.fromhex("12 09 06 00 00 3E 4A 0E 67")
    UIF13 = bytes.fromhex("12 09 06 00 00 3E 78 0E 55")
    UIF14 = bytes.fromhex("12 09 06 00 00 3E A6 0E 8B")
    FAULT_COUNT = bytes.fromhex("12 05 04 00 13")
    STORED = bytes.fromhex("12 05 04 01 12")
    SHADOW = bytes.fromhex("12 05 14 01 02")
    ENGINE = bytes.fromhex("12 05 0B 03 1F")
    VANOS = bytes.fromhex("12 05 0B 90 8C")
    TRIMS = bytes.fromhex("12 05 0B 91 8D")
    SWITCHES = bytes.fromhex("12 05 0B 04 18")
    IDLE = bytes.fromhex("12 05 0B 92 8E")
    RON = bytes.fromhex("12 05 0B 93 8F")
    PRE1 = bytes.fromhex("12 09 0B 02 0E 00 00 01 1D")
    PRE2 = bytes.fromhex("12 09 0B 02 0E 00 00 02 1E")
    POST1 = bytes.fromhex("12 09 0B 02 0E 00 00 19 05")
    POST2 = bytes.fromhex("12 09 0B 02 0E 00 00 1A 06")


UIF = tuple(request for request in Read if request.name.startswith("UIF"))
# Match by equality only. Never copy a pointer into an outgoing request.
SLOT_STARTS = tuple(0x3C40 + index * 46 for index in range(14))

type Request = Callable[[Read], bytes]
type Results = dict[str, Any]


def require_size(frame: bytes, expected: int) -> None:
    if len(frame) != expected:
        raise ReadError(f"Unexpected reply size {len(frame)} (expected {expected})")


def identification(frame: bytes) -> dict[str, str]:
    """The extended plans target the one basic unit observed at first contact."""
    require_size(frame, 46)
    if frame[3:10] != b"7511570" or not frame[10:22].isdigit() or not frame[32:36].isdigit():
        raise ReadError("Unrecognised DME identification. Check the original IDENT separately.")
    return {
        "bmw_part": frame[3:10].decode(),
        "hardware_index": frame[10:12].decode(),
        "coding_index": frame[12:14].decode(),
        "diagnosis_index": frame[14:16].decode(),
        "bus_index": frame[16:18].decode(),
        "manufacture_week": frame[18:20].decode(),
        "manufacture_year_yy": frame[20:22].decode(),
        "software_index": frame[32:34].decode(),
        "change_index": frame[34:36].decode(),
    }


def version(frame: bytes) -> str:
    require_size(frame, 10)
    if not re.fullmatch(rb"4300[0-9]{2}", frame[3:-1]):
        raise ReadError("Unrecognised MS43 version field")
    return "MS" + frame[3:-1].decode()


def software(request: Request, result: Results) -> None:
    result["calibration_version"] = version(request(Read.CALIBRATION))
    result["program_version"] = version(request(Read.PROGRAM))
    if result["calibration_version"] != result["program_version"]:
        raise ReadError("Program and calibration versions differ. Verify independently.")
    dataset = request(Read.DATASET)
    require_size(dataset, 12)
    if not re.fullmatch(rb"[A-Za-z0-9_-]{8}", dataset[3:-1]):
        raise ReadError("Unrecognised calibration dataset identifier")
    result["dataset"] = dataset[3:-1].decode()


def _part_number(field: bytes) -> int:
    number = int.from_bytes(field, "big")
    if not 1_000_000 <= number <= 9_999_999:
        raise ReadError("Unexpected UIF number encoding. Assembly unconfirmed.")
    return number


def assembly(request: Request, result: Results) -> None:
    table = request(Read.REFERENCES)
    if len(table) < 67:
        raise ReadError("Reference table too short for the UIF pointer")
    start = int.from_bytes(table[63:66], "big")
    if start not in SLOT_STARTS:
        raise ReadError("Unknown UIF slot. No programming record requested.")
    active = SLOT_STARTS.index(start)
    result["referenced_slot"] = active + 1
    result["records_newest_first"] = []
    # Each slot has a different reviewed request. Never resend a request.
    for index in range(active, -1, -1):
        frame = request(UIF[index])
        require_size(frame, 18)
        record = {
            "slot": index + 1,
            "assembly_candidate": _part_number(frame[13:17]),
            "software_number": _part_number(frame[3:7]),
        }
        result["records_newest_first"].append(record)


# Short descriptions for the baseline concerns only. Do not prescribe repairs.
FAULT_NAMES = {
    18: "Exhaust camshaft sensor",
    19: "Exhaust VANOS solenoid",
    21: "Intake VANOS solenoid",
    38: "Clutch switch",
    65: "Intake camshaft sensor",
    83: "Crankshaft sensor",
    103: "Intake VANOS reference",
    104: "Exhaust VANOS reference",
    105: "Intake VANOS movement",
    106: "Exhaust VANOS movement",
    168: "Thermostat stuck open",
    202: "Mixture control limit, bank 1",
    203: "Mixture control limit, bank 2",
    204: "Idle speed",
    211: "Idle valve",
    227: "Mixture adaptation limit, bank 1",
    228: "Mixture adaptation limit, bank 2",
    235: "Pre-cat trim control, bank 1",
    236: "Pre-cat trim control, bank 2",
    **{code: f"Misfire, cylinder {code - 237}" for code in range(238, 244)},
    244: "Crankshaft segment timing",
}


# Four recorded conditions in wire order for each reviewed fault location.
# Kept outside the saved record, which holds raw bytes. See ms43-reader.md for the source.
SENSOR_CONDITIONS = ("speed_rpm", "engine_state_raw", "oil_C", "supply_V")
SOLENOID_CONDITIONS = ("supply_V", "engine_state_raw", "oil_C", "intake_C")
LIMIT_CONDITIONS = ("speed_rpm", "coolant_C", "precat_ohm", "precat_V")
MIXTURE_CONDITIONS = ("speed_rpm", "air_mg_stroke", "coolant_C", "lambda_mean_pct")
TRIM_CONDITIONS = ("precat_min_V", "precat_max_V", "cat_diag", "cycle_ratio")
MISFIRE_CONDITIONS = ("coolant_C", "n_tol_rpm", "maf_tol_mg_stroke", "maf_bol_mg_stroke")
CONDITIONS = {
    18: SENSOR_CONDITIONS,
    65: SENSOR_CONDITIONS,
    83: SENSOR_CONDITIONS,
    19: SOLENOID_CONDITIONS,
    21: SOLENOID_CONDITIONS,
    38: ("speed_rpm", "coolant_C", "intake_C", "supply_V"),
    103: ("intake_raw_deg", "intake_ref_deg", "speed_rpm", "oil_C"),
    104: ("exhaust_raw_deg", "exhaust_ref_deg", "speed_rpm", "oil_C"),
    105: ("speed_rpm", "oil_C", "intake_actual_deg", "intake_target_deg"),
    106: ("speed_rpm", "oil_C", "exhaust_actual_deg", "exhaust_target_deg"),
    168: ("speed_rpm", "air_mg_stroke", "coolant_outlet_C", "coolant_C"),
    202: LIMIT_CONDITIONS,
    203: LIMIT_CONDITIONS,
    204: ("speed_rpm", "throttle_deg", "idle_pct", "air_mg_stroke"),
    211: ("air_kg_h", "speed_rpm", "pedal_deg", "idle_pct"),
    227: MIXTURE_CONDITIONS,
    228: MIXTURE_CONDITIONS,
    235: TRIM_CONDITIONS,
    236: TRIM_CONDITIONS,
    **dict.fromkeys(range(238, 244), MISFIRE_CONDITIONS),
    244: ("speed_rpm", "air_mg_stroke", "coolant_C", "supply_V"),
}
CONDITION_SCALES = {
    "speed_rpm": (32, 0),
    "engine_state_raw": (1, 0),
    "oil_C": (0.796, -48),
    "intake_C": (0.7471, -48),
    "supply_V": (0.102, 0),
    "coolant_C": (0.75, -48),
    "coolant_outlet_C": (0.7471, -48),
    "air_mg_stroke": (5.44706, 0),
    "air_kg_h": (5.44706, 0),
    "throttle_deg": (0.782, 0),
    "pedal_deg": (0.4686, 0),
    "idle_pct": (0.3921, 0),
    "precat_ohm": (1, 0),
    "precat_V": (0.005, 0),
    "precat_min_V": (0.005, 0),
    "precat_max_V": (0.005, 0),
    "cat_diag": (1.0039, 0),
    "cycle_ratio": (0.0039, 0),
    "lambda_mean_pct": (0.3906, -50),
    "n_tol_rpm": (32, 0),
    "maf_tol_mg_stroke": (5.44706, 0),
    "maf_bol_mg_stroke": (5.44706, 0),
    **{f"intake_{kind}_deg": (0.8456, 60) for kind in ("raw", "ref", "actual", "target")},
    **{f"exhaust_{kind}_deg": (0.8456, -60) for kind in ("raw", "ref", "actual", "target")},
}


def fault_conditions(code: int, raw: list[int]) -> dict[str, float]:
    """Scale the recorded condition bytes. Empty for codes without a reviewed order."""
    if code not in CONDITIONS:
        return {}
    values = {}
    for name, value in zip(CONDITIONS[code], raw, strict=True):
        factor, offset = CONDITION_SCALES[name]
        # Retain sub-centivolt and cycle-ratio steps. Keep the published decimal scales.
        values[name] = round(value * factor + offset, 4 if factor < 0.01 else 2)
    return values


def _entries(payload: bytes, count: int) -> list[Results]:
    # Only interpret complete ten-byte records. The record offsets are inferred.
    if len(payload) != count * 10:
        raise ReadError("Unrecognised fault layout or partial page. No entries decoded.")
    entries = []
    for pos in range(0, len(payload), 10):
        code = payload[pos]
        if code == 0:
            raise ReadError("Invalid fault location. No entries decoded.")
        entries.append(
            {
                "code": code,
                "hex": f"0x{code:02X}",
                "description": FAULT_NAMES.get(code, "Unmapped MS43 code"),
                "present_bit": bool(payload[pos + 1] & 0x40),
                "frequency": payload[pos + 2],
                "logistic_counter": payload[pos + 3],
                "condition_bytes": list(payload[pos + 4 : pos + 8]),
                "operating_hours": _word(payload, pos + 8) / 10,
            }
        )
    return entries


def faults(request: Request, result: Results) -> None:
    header = request(Read.FAULT_COUNT)
    require_size(header, 9)
    count = header[3]
    result["stored_count"] = count
    result["provisional_operating_hours"] = {
        "last_clear": _word(header, 4) / 10,
        "now": _word(header, 6) / 10,
    }
    if not count:
        return
    if count > 25:
        raise ReadError("Too many entries for one DS2 frame. Details unavailable.")
    payload = request(Read.STORED)[3:-1]
    has_count = len(payload) == 1 + 10 * count and payload[0] == count
    if has_count:
        payload = payload[1:]
    result["provisional_stored_entries"] = _entries(payload, count)
    result["entry_layout"] = "count-prefixed" if has_count else "entries-only"


def shadow(request: Request, result: Results) -> None:
    frame = request(Read.SHADOW)
    payload = frame[3:-1]
    try:
        _shadow_entries(payload, result)
    except ReadError:
        # Preserve the received check byte so offline analysis can recheck the saved payload.
        result["undecoded_shadow_payload"] = payload.hex(" ")
        result["shadow_checksum"] = frame[-1]
        raise


def rejected_shadow_issue(payload: bytes) -> str | None:
    """Recheck a private saved payload offline. Never return decoded entries."""
    result: Results = {}
    try:
        _shadow_entries(payload, result)
    except ReadError:
        return result.get("shadow_issue")
    return None


def _shadow_entries(payload: bytes, result: Results) -> None:
    if not payload:
        result["shadow_issue"] = "missing_prefix"
        raise ReadError("Missing shadow count")
    if (len(payload) - 1) % 10:
        result["shadow_issue"] = "unsupported_length"
        raise ReadError("Unsupported shadow reply length. Count unknown.")
    if len(payload) - 1 != 10 * payload[0]:
        result["shadow_issue"] = "count_mismatch"
        raise ReadError("Shadow count does not match the page. Count unknown.")
    try:
        result["provisional_shadow_entries"] = _entries(payload[1:], payload[0])
    except ReadError:
        result["shadow_issue"] = "invalid_location"
        raise


def _word(frame: bytes, offset: int) -> int:
    return int.from_bytes(frame[offset : offset + 2], "big")


def engine_check(request: Request, result: Results) -> None:
    engine = request(Read.ENGINE)
    require_size(engine, 45)
    result["engine"] = {
        "rpm": _word(engine, 3),
        "speed_kmh": engine[5],
        "maf_kg_h": _word(engine, 10) * 0.25,
        "pedal_degrees": round(_word(engine, 6) * 0.0018311, 2),
        "throttle_degrees": round(_word(engine, 8) * 0.0018311, 2),
        "idle_valve_pct": round(_word(engine, 21) * 0.0015, 2),
        "intake_C": engine[12] * 0.75 - 48,
        "coolant_C": engine[13] * 0.75 - 48,
        "oil_C": round(engine[14] * 0.796 - 48, 1),
        "coolant_outlet_C": engine[15] * 0.75 - 48,
        "ignition_crank_deg": 72 - engine[16] * 0.375,
        "injection_bank1_ms": round(_word(engine, 17) * 0.0053333, 4),
        "terminal15_V": round(engine[25] * 0.10156, 2),
        "load_mg_stroke": round(_word(engine, 34) * 0.0212, 4),
        "nl2_V": round(_word(engine, 36) * 0.0000778, 5),
        "nl5_V": round(_word(engine, 38) * 0.0000778, 5),
        "fan_duty_pct": round(engine[40] * 0.39063, 2),
        "pressure_hPa": round(_word(engine, 41) * 0.08292, 2),
        "supply_V": round(engine[43] * 0.10156, 2),
        "lambda_integrator_bank1_pct": round(_word(engine, 26) * 0.0015259 - 50, 2),
        "lambda_integrator_bank2_pct": round(_word(engine, 28) * 0.0015259 - 50, 2),
    }
    if engine[5]:
        raise ReadError("Nonzero vehicle speed. Stationary checks only.")
    if not 12.0 <= engine[43] * 0.10156 <= 15.0:
        raise ReadError("Reported supply outside the reader's 12-15 V window. Stop and verify.")


def ron(request: Request, result: Results) -> None:
    """Provisional unitless knock adaptation. No inference of fuel grade."""
    frame = request(Read.RON)
    require_size(frame, 6)
    result["ron_factor"] = round(_word(frame, 3) * 0.00001526, 6)


def snapshot(request: Request, result: Results) -> None:
    cams = request(Read.VANOS)
    require_size(cams, 16)
    result["vanos_crank_degrees"] = {
        "intake_actual": cams[3] * 0.375 + 60,
        "intake_target": cams[4] * 0.375 + 60,
        "exhaust_actual": -cams[9] * 0.375 - 60,
        "exhaust_target": -cams[10] * 0.375 - 60,
    }
    trims = request(Read.TRIMS)
    require_size(trims, 13)
    result["adaptations"] = {
        "additive_bank1_ms": round(_word(trims, 4) * 0.004 - 131.072, 3),
        "multiplicative_bank1_pct": round(_word(trims, 6) * 0.001526 - 50, 2),
        "additive_bank2_ms": round(_word(trims, 8) * 0.004 - 131.072, 3),
        "multiplicative_bank2_pct": round(_word(trims, 10) * 0.001526 - 50, 2),
    }


def idle(request: Request, result: Results) -> None:
    switches = request(Read.SWITCHES)
    require_size(switches, 10)
    result["switch_bits"] = {
        "clutch": bool(switches[3] & 0x10),
        "brake_light": bool(switches[3] & 0x08),
        "ac": bool(switches[3] & 0x40),
        "idle": (switches[3] & 3) == 1,
    }
    frame = request(Read.IDLE)
    require_size(frame, 30)
    result["idle_adaptation_pct"] = {
        key: round(int.from_bytes(frame[i : i + 2], "big", signed=True) * 0.001526, 3)
        for key, i in (("base", 3), ("drive", 5), ("ac", 7))
    }


def oxygen(request: Request, result: Results) -> None:
    readings = {}
    for channel in (Read.PRE1, Read.PRE2, Read.POST1, Read.POST2):
        frame = request(channel)
        require_size(frame, 6)
        adc = _word(frame, 3)
        if adc > 1023:
            raise ReadError("Unexpected oxygen sensor ADC range")
        readings[channel.name] = round(adc * 0.0048828, 3)
    result["sequential_oxygen_adc_V"] = readings


PLANS = {
    "software": software,
    "assembly": assembly,
    "faults": faults,
    "shadow": shadow,
    "snapshot": snapshot,
    "idle": idle,
    "oxygen": oxygen,
    "ron": ron,
}
