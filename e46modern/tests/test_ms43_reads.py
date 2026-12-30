"""Synthetic DS2 layouts. No captures, identifiers, hardware or serial imports."""

import unittest
from functools import reduce
from operator import xor

from ms43_reads import (
    PLANS,
    SLOT_STARTS,
    UIF,
    Read,
    ReadError,
    assembly,
    engine_check,
    fault_conditions,
    faults,
    identification,
    idle,
    oxygen,
    shadow,
    snapshot,
    software,
)


def reply(payload: bytes, status: int = 0xA0) -> bytes:
    body = bytes([0x12, len(payload) + 4, status]) + payload
    return body + bytes([reduce(xor, body)])


def references(address: int) -> bytes:
    return reply(bytes(60) + address.to_bytes(3, "big"))


def slot(number: int) -> bytes:
    return reply((number + 1).to_bytes(4, "big") + bytes(6) + number.to_bytes(4, "big"))


# Public MS43 basic part number with synthetic indexes and unused fields.
FAKE_IDENT = reply(b"7511570" + b"010203042505" + b"X" * 10 + b"0908" + bytes(9))


class DecodeTests(unittest.TestCase):
    def test_strict_identity_and_selected_fields(self) -> None:
        self.assertEqual(
            identification(FAKE_IDENT),
            dict(
                bmw_part="7511570",
                hardware_index="01",
                coding_index="02",
                diagnosis_index="03",
                bus_index="04",
                manufacture_week="25",
                manufacture_year_yy="05",
                software_index="09",
                change_index="08",
            ),
        )
        for bad in (
            FAKE_IDENT[:-1],
            FAKE_IDENT.replace(b"7511570", b"7511571"),
            FAKE_IDENT.replace(b"0102", b"01X2"),
        ):
            with self.assertRaises(ReadError):
                identification(bad)

    def test_software_requires_two_consistent_fields(self) -> None:
        frames = {
            Read.CALIBRATION: reply(b"430037"),
            Read.PROGRAM: reply(b"430037"),
            Read.DATASET: reply(b"C123abcd"),
        }
        result = {}
        software(frames.__getitem__, result)
        self.assertEqual(
            result,
            {
                "calibration_version": "MS430037",
                "program_version": "MS430037",
                "dataset": "C123abcd",
            },
        )
        del frames[Read.DATASET]
        for field in (b"430069", b"4300x7", b"43003", b"420037"):
            frames[Read.PROGRAM] = reply(field)
            with self.assertRaises(ReadError):
                software(frames.__getitem__, {})

    def test_only_exact_uif_slots_are_accepted(self) -> None:
        for pointer in (0, 0x3C3F, 0x3C41, 0x3EC4, 0xFFFFFF, 0x013C40):
            with self.subTest(pointer=pointer), self.assertRaises(ReadError):
                assembly({Read.REFERENCES: references(pointer)}.__getitem__, {})
        with self.assertRaises(ReadError):
            assembly({Read.REFERENCES: reply(bytes(62))}.__getitem__, {})

    def test_uif_latest_and_older_slots(self) -> None:
        for active in range(14):
            calls: list[Read] = []

            def lookup(item: Read, active: int = active, calls: list[Read] = calls) -> bytes:
                calls.append(item)
                if item == Read.REFERENCES:
                    return references(0x3C40 + active * 46)
                return slot(7_000_000 + UIF.index(item))

            result = {}
            assembly(lookup, result)
            self.assertEqual(calls, [Read.REFERENCES, *reversed(UIF[: active + 1])])
            self.assertEqual(result["referenced_slot"], active + 1)
            latest = result["records_newest_first"][0]
            self.assertEqual(latest["assembly_candidate"], 7_000_000 + active)
            self.assertEqual(latest["software_number"], 7_000_001 + active)

    def test_unprogrammed_or_unrecognised_fields_stop(self) -> None:
        for row in (reply(bytes(14)), reply(b"\xff" * 14), slot(500), reply(bytes(13))):
            with self.assertRaises(ReadError):
                assembly(
                    {Read.REFERENCES: references(SLOT_STARTS[1]), Read.UIF02: row}.__getitem__, {}
                )

    def test_fault_counts_and_codes(self) -> None:
        result = {}
        frames = {Read.FAULT_COUNT: reply(bytes(5))}
        faults(frames.__getitem__, result)
        self.assertEqual(result["stored_count"], 0)
        self.assertNotIn("provisional_stored_entries", result)
        frames[Read.FAULT_COUNT] = reply(b"\x02" + bytes(4))
        entries = b"\xec\x40" + bytes(8) + b"\xe4\x00" + bytes(8)
        for prefix in (b"", b"\x02"):
            frames[Read.STORED] = reply(prefix + entries)
            faults(frames.__getitem__, result)
            codes = result["provisional_stored_entries"]
            self.assertEqual([x["code"] for x in codes], [236, 228])
            self.assertEqual([x["present_bit"] for x in codes], [True, False])
        shadow({Read.SHADOW: reply(b"\x02" + entries)}.__getitem__, result)
        self.assertEqual(result["provisional_shadow_entries"], result["provisional_stored_entries"])
        for bad in (b"", entries[:10], b"\x01" + entries, bytes(20)):
            frames[Read.STORED] = reply(bad)
            with self.assertRaises(ReadError):
                faults(frames.__getitem__, {})
        with self.assertRaises(ReadError):
            shadow({Read.SHADOW: reply(b"")}.__getitem__, {})

    def test_fault_hours_same_header_with_or_without_entries(self) -> None:
        for count in (0, 1):
            frames = {Read.FAULT_COUNT: reply(bytes([count, 1, 2, 2, 3]))}
            if count:
                frames[Read.STORED] = reply(bytes([18]) + bytes(9))
            result = {}
            faults(frames.__getitem__, result)
            self.assertEqual(
                result["provisional_operating_hours"], {"last_clear": 25.8, "now": 51.5}
            )
        for length in (0, 8, 10, 60):
            result = {}
            with self.assertRaises(ReadError):
                faults({Read.FAULT_COUNT: bytes(length)}.__getitem__, result)
            self.assertEqual(result, {})

    def test_shadow_failure_keeps_category_and_payload(self) -> None:
        for payload, reason in (
            (b"", "missing_prefix"),
            (bytes(56), "unsupported_length"),
            (bytes([2]) + bytes(10), "count_mismatch"),
            (bytes([1]) + bytes(10), "invalid_location"),
        ):
            result = {}
            with self.assertRaises(ReadError):
                shadow({Read.SHADOW: reply(payload)}.__getitem__, result)
            self.assertEqual(
                result,
                {
                    "shadow_issue": reason,
                    "undecoded_shadow_payload": payload.hex(" "),
                    "shadow_checksum": reply(payload)[-1],
                },
            )

    def test_entry_fields_and_conditions(self) -> None:
        # 18: frequency 3, logistic counter 40, 800 RPM, state 2, oil 82.54 C, 13.87 V, 5132.1 h.
        entry = bytes([18, 0x60, 3, 40, 25, 2, 0xA4, 136]) + (51321).to_bytes(2, "big")
        frames = {
            Read.FAULT_COUNT: reply(b"\x01" + bytes(4)),
            Read.STORED: reply(b"\x01" + entry),
        }
        result = {}
        faults(frames.__getitem__, result)
        (stored,) = result["provisional_stored_entries"]
        self.assertEqual((stored["frequency"], stored["logistic_counter"]), (3, 40))
        self.assertEqual(stored["condition_bytes"], [25, 2, 0xA4, 136])
        self.assertEqual(stored["operating_hours"], 5132.1)
        self.assertEqual(
            fault_conditions(18, stored["condition_bytes"]),
            {"speed_rpm": 800, "engine_state_raw": 2, "oil_C": 82.54, "supply_V": 13.87},
        )
        self.assertEqual(
            fault_conditions(21, [136, 2, 0xA4, 100]),
            {"supply_V": 13.87, "engine_state_raw": 2, "oil_C": 82.54, "intake_C": 26.71},
        )
        self.assertEqual(fault_conditions(255, [1, 2, 3, 4]), {})

    def test_recorded_conditions_have_fault_specific_order_and_units(self) -> None:
        for code, expected in (
            (38, (800, -33, -25.59, 4.08)),
            (103, (81.14, 76.91, 960, -16.16)),
            (104, (-38.86, -43.09, 960, -16.16)),
            (105, (800, -32.08, 85.37, 93.82)),
            (106, (800, -32.08, -34.63, -26.18)),
            (168, (800, 108.94, -25.59, -18)),
            (202, (800, -33, 30, 0.2)),
            (203, (800, -33, 30, 0.2)),
            (204, (800, 15.64, 11.76, 217.88)),
            (211, (136.18, 640, 14.06, 15.68)),
            (227, (800, 108.94, -25.5, -34.38)),
            (228, (800, 108.94, -25.5, -34.38)),
            (235, (0.125, 0.1, 30.12, 0.156)),
            (236, (0.125, 0.1, 30.12, 0.156)),
            (238, (-29.25, 640, 163.41, 217.88)),
            (243, (-29.25, 640, 163.41, 217.88)),
            (244, (800, 108.94, -25.5, 4.08)),
        ):
            with self.subTest(code=code):
                self.assertEqual(tuple(fault_conditions(code, [25, 20, 30, 40]).values()), expected)
        with self.assertRaises(ValueError):
            fault_conditions(18, [1, 2, 3])

    def test_snapshot_uses_frame_offsets_and_units(self) -> None:
        engine = bytearray(41)
        engine[:2] = (750).to_bytes(2, "big")
        engine[7:9] = b"\x00\x30"
        engine[10] = 180
        engine[23:27] = b"\x80\x00\x80\x00"
        engine[40] = 125
        frames = {
            Read.ENGINE: reply(bytes(engine)),
            Read.VANOS: reply(bytes([64, 63]) + bytes(4) + bytes([80, 81]) + bytes(4)),
            Read.TRIMS: reply(bytes.fromhex("00 80 FA 80 00 7F 06 80 00")),
        }
        result = {}
        engine_check(frames.__getitem__, result)
        snapshot(frames.__getitem__, result)
        self.assertEqual(result["engine"]["rpm"], 750)
        self.assertEqual(result["engine"]["supply_V"], 12.7)
        self.assertEqual(result["engine"]["coolant_C"], 87)
        self.assertEqual(result["engine"]["maf_kg_h"], 12)
        self.assertEqual(result["vanos_crank_degrees"]["intake_actual"], 84)
        self.assertEqual(result["vanos_crank_degrees"]["exhaust_target"], -90.375)
        self.assertEqual(result["adaptations"]["additive_bank1_ms"], 1)
        self.assertEqual(result["adaptations"]["additive_bank2_ms"], -1)
        engine[2] = 1
        with self.assertRaises(ReadError):
            engine_check({Read.ENGINE: reply(bytes(engine))}.__getitem__, {})

    def test_ron_documented_scale_and_byte_order(self) -> None:
        for word, expected in ((0, 0), (0x102, 0.003937), (32768, 0.500040), (65535, 1.000064)):
            with self.subTest(word=word):
                result = {}
                frame = reply(word.to_bytes(2, "big"))
                PLANS["ron"]({Read.RON: frame}.__getitem__, result)
                self.assertEqual(result, {"ron_factor": expected})

    def test_more_engine_channels_from_same_frame(self) -> None:
        payload = bytearray(41)
        payload[12:16] = bytes.fromhex("80 D0 01 2C")
        payload[22] = 125
        payload[31:40] = bytes.fromhex("01 F4 01 00 02 00 80 2E E0")
        payload[40] = 130
        result = {}
        engine_check({Read.ENGINE: reply(bytes(payload))}.__getitem__, result)
        values = result["engine"]
        self.assertEqual(values["coolant_outlet_C"], 48)
        self.assertEqual(values["ignition_crank_deg"], -6)
        self.assertEqual(values["injection_bank1_ms"], 1.6)
        self.assertEqual(values["terminal15_V"], 12.7)
        self.assertEqual(values["load_mg_stroke"], 10.6)
        self.assertEqual(values["nl2_V"], 0.01992)
        self.assertEqual(values["nl5_V"], 0.03983)
        self.assertEqual(values["fan_duty_pct"], 50)
        self.assertEqual(values["pressure_hPa"], 995.04)

    def test_plans_reject_short_replies(self) -> None:
        for plan in PLANS.values():
            with self.subTest(plan=plan), self.assertRaises(ReadError):
                plan(lambda _: reply(b""), {})

    def test_idle_signed_adaptation_and_switches(self) -> None:
        frames = {
            Read.SWITCHES: reply(b"\x11" + bytes(5)),
            Read.IDLE: reply(b"\xfc\x18" + bytes(24)),
        }
        result = {}
        idle(frames.__getitem__, result)
        self.assertEqual(result["idle_adaptation_pct"]["base"], -1.526)
        self.assertEqual(
            result["switch_bits"], {"clutch": True, "brake_light": False, "ac": False, "idle": True}
        )

    def test_oxygen_scale_and_invalid_adc(self) -> None:
        result = {}
        oxygen(lambda _: reply(b"\x02\x00"), result)
        self.assertEqual(result["sequential_oxygen_adc_V"]["PRE1"], 2.5)
        with self.assertRaises(ReadError):
            oxygen(lambda _: reply(b"\x04\x00"), {})
