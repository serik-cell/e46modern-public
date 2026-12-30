"""Offline baseline tests. Temporary records and the reader's synthetic transport only."""

import csv
import io
import json
import os
import struct
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import e46_baseline as baseline
import e46_ms43 as reader
import e46_workshop as workshop
from ms43_reads import (
    CONDITIONS,
    FAULT_NAMES,
    Read,
    ReadError,
    Results,
    fault_conditions,
    identification,
    shadow,
)

from tests.support import serial_module
from tests.test_ms43_cli import Cable, reply
from tests.test_ms43_reads import FAKE_IDENT, references, slot


class BaselineTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"LOCALAPPDATA": temp}))
        self.enterContext(patch.dict("sys.modules", {"serial": None}))
        self.enterContext(
            patch.object(reader.preflight, "enumerate_ports", side_effect=AssertionError)
        )
        self.folder = reader.sessions()
        self.start = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)

    def store(self, minute: int, record: Results) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        when = self.start + timedelta(minutes=minute)
        file = self.folder / f"{when:%Y%m%dT%H%M%S.%fZ}-{record['tool']}.json"
        data = {
            "utc_start": when.isoformat(),
            "utc_end": (when + timedelta(seconds=5)).isoformat(),
            "exit_code": 0,
            "port": "PRIVATE",
            **record,
        }
        file.write_text(json.dumps(data), encoding="utf-8")
        return file

    def contact(self, minute: int = 0, success: bool = True) -> Path:
        return self.store(
            minute,
            {
                "tool": "e46_first_contact",
                "transmission_attempted": True,
                "bytes_sent": "12 04 00 16",
                "bytes_written": 4,
                "echo": "12 04 00 16",
                "response": FAKE_IDENT.hex() if success else "",
                "exit_code": 0 if success else 1,
            },
        )

    def attempt(self, mode: str, cable: Cable | None = None) -> Results:
        data: Results = {
            "tool": reader.TOOL,
            "version": reader.VERSION,
            "mode": mode,
            "state": "complete",
            "steps": [],
            "provisional_results": {},
        }
        with patch.dict("sys.modules", {"serial": serial_module(cable or Cable())}):
            reader.run_plan("COM3", mode, data, identification(FAKE_IDENT))
        return data

    def output(self, expected: int, *args: str) -> str:
        stream = io.StringIO()
        with redirect_stdout(stream), redirect_stderr(stream):
            self.assertEqual(baseline.main(list(args)), expected)
        text = stream.getvalue()
        for private in ("PRIVATE", "XXXXXXXXXX", FAKE_IDENT.hex(), str(self.folder), "C123abcd"):
            self.assertNotIn(private, text)
        return text

    def test_no_contact_no_files_or_hardware(self) -> None:
        self.assertIn("No local first-contact", self.output(1))
        self.assertFalse(self.folder.exists())
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
            baseline.main(["--port", "COM3"])
        self.assertEqual(caught.exception.code, 2)

    def test_battery_adjacent_checks_and_legacy_shadow(self) -> None:
        self.assertIn("No local first-contact", self.output(1, "--battery"))
        self.contact()
        self.assertIn("No attempt", self.output(1, "--battery"))
        self.store(1, self.attempt("check"))
        self.assertIn("Terminal 15", self.output(0, "--battery"))
        data = self.attempt("shadow")
        data.update(version="0.1.0", state="incomplete", exit_code=1, error="PRIVATE")
        del data["provisional_results"]["provisional_shadow_entries"]
        del data["provisional_results"]["engine"]["terminal15_V"]
        data["steps"][2]["reply_length"] = 60
        data["provisional_results"]["engine"]["supply_V"] = 12.49
        self.store(2, data)
        before = {p: p.read_bytes() for p in self.folder.iterdir()}
        text = self.output(1, "--battery")
        self.assertIn("2026-01-01 12:02:00", text)
        self.assertIn("shadow (incomplete)", text)
        self.assertIn("DME supply 12.49 V", text)
        self.assertIn("Supply change -0.21 V", text)
        self.assertNotIn("Terminal 15", text)
        self.assertNotIn("%", text)
        self.assertEqual(before, {p: p.read_bytes() for p in self.folder.iterdir()})
        self.contact(3)
        self.assertNotIn("12.49", self.output(1, "--battery"))

    def test_battery_does_not_skip_an_attempt_or_join_utc_days(self) -> None:
        self.contact()
        self.store(1, self.attempt("check"))
        self.store(2, {"tool": reader.TOOL, "mode": "ron", "state": "incomplete"})
        self.assertNotIn("12.70", self.output(1, "--battery"))
        self.store(3, self.attempt("faults"))
        self.assertNotIn("Supply change", self.output(0, "--battery"))
        self.store(1441, self.attempt("check"))
        self.assertNotIn("Supply change", self.output(0, "--battery"))
        self.store(1442, self.attempt("check") | {"utc_end": "2026-01-02T12:03:00+00:00"})
        self.store(1443, self.attempt("check"))
        self.assertNotIn("Supply change", self.output(0, "--battery"))
        running = self.attempt("idle")
        running["provisional_results"]["engine"]["rpm"] = 750
        self.store(1444, running)
        self.assertNotIn("12.70", self.output(1, "--battery"))

    def test_battery_respects_stop_and_validation(self) -> None:
        self.contact()
        for voltage in (11.98, 15.03):
            data = self.attempt("check")
            data["provisional_results"]["engine"]["supply_V"] = voltage
            data.update(state="incomplete", exit_code=1, error="PRIVATE")
            self.store(1, data)
            self.assertIn("STOP", self.output(1, "--battery"))
        for path, value in (
            (["version"], "PRIVATE"),
            (["steps", 1, "validated"], False),
            (["steps", 1, "reply_length"], 44),
            (["provisional_results", "ident", "hardware_index"], "99"),
            (["provisional_results", "engine", "supply_V"], float("nan")),
            (["provisional_results", "engine", "supply_V"], True),
            (["provisional_results", "engine", "supply_V"], 11.98),
            (["provisional_results", "engine", "terminal15_V"], "PRIVATE"),
            (["provisional_results", "engine", "speed_kmh"], 1),
        ):
            with self.subTest(path=path, value=value):
                data = self.attempt("check")
                target = data
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                self.store(1, data)
                self.assertIn("Cannot validate", self.output(2, "--battery"))

    def test_private_workshop_csv_and_incomplete_latest_attempt(self) -> None:
        self.contact()
        for minute, mode in enumerate(reader.LIVE_MODES, 1):
            data = self.attempt(mode)
            if mode == "faults":
                data["provisional_results"]["provisional_stored_entries"][0]["description"] = (
                    "=PRIVATE()"
                )
            self.store(minute, data)
        reports = self.folder.parent / "workshop" / "reports"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(workshop.main([]), 0)
        (first,) = reports.glob("*.csv")
        original = first.read_bytes()
        self.assertTrue(original.startswith(b"\xef\xbb\xbf"))
        text = original.decode("utf-8-sig")
        for field in ("PRIVATE", "XXXXXXXXXX", FAKE_IDENT.hex(), "C123abcd", "COM3", "7512206"):
            self.assertNotIn(field, text)
        rows = list(csv.reader(io.StringIO(text), delimiter=";"))
        self.assertTrue(all(len(row) == 5 for row in rows))
        self.assertIn(["DME-spänning", "12,70", "V"], [row[2:] for row in rows])
        self.assertIn("228 (0xE4)", text)
        self.assertIn("Skuggminne;Antal poster;0;", text)
        self.assertIn("0,500040", text)
        self.assertNotIn("faktiskt", text)
        data = self.attempt("shadow")
        data.update(version="0.3.0", state="incomplete", exit_code=1, error="PRIVATE")
        del data["provisional_results"]["provisional_shadow_entries"]
        data["steps"][2]["reply_length"] = 60
        self.store(10, data)
        before = {p: p.read_bytes() for p in self.folder.iterdir()}
        with redirect_stdout(io.StringIO()):
            self.assertEqual(workshop.main([]), 1)
        (second,) = set(reports.glob("*.csv")) - {first}
        self.assertEqual(original, first.read_bytes())
        text = second.read_text(encoding="utf-8-sig")
        self.assertIn("Skuggminne;Ofullständig avläsning;Resultat okänt", text)
        self.assertIn("Okänt svarsformat;60;byte", text)
        self.assertNotIn("Skuggminne;Antal poster", text)
        self.assertNotIn("PRIVATE", text)
        self.assertEqual(before, {p: p.read_bytes() for p in self.folder.iterdir()})

    def test_workshop_refuses_invalid_or_missing_data_and_cleans_up(self) -> None:
        reports = self.folder.parent / "workshop" / "reports"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(workshop.main([]), 1)
            self.contact(success=False)
            self.assertEqual(workshop.main([]), 1)
            self.contact()
            bad = self.attempt("software")
            bad["provisional_results"]["program_version"] = "=PRIVATE()"
            self.store(1, bad)
            self.assertEqual(workshop.main([]), 2)
            self.assertFalse(reports.exists())
            self.store(1, self.attempt("software"))
            with patch.object(os, "link", side_effect=FileExistsError):
                self.assertEqual(workshop.main([]), 2)
            self.assertEqual(list(reports.iterdir()), [])
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            workshop.main(["--port", "COM3"])

    def test_shadow_reason_uses_only_validated_metadata(self) -> None:
        self.contact()
        data = self.attempt("shadow")
        data.update(version="0.3.0", state="incomplete", exit_code=1, error="PRIVATE")
        result = data["provisional_results"]
        del result["provisional_shadow_entries"]
        for length, reason, expected in (
            (4, "missing_prefix", "missing count"),
            (5, "count_mismatch", "count and page disagree"),
            (15, "invalid_location", "invalid fault location"),
            (15, "missing_prefix", "Incomplete or failed"),
            (5, "invalid_location", "Incomplete or failed"),
            (15, "PRIVATE", "Incomplete or failed"),
        ):
            result["shadow_issue"] = reason
            data["steps"][2]["reply_length"] = length
            self.store(1, data)
            self.assertIn(expected, self.output(1))

    def test_all_modes_and_private_fields(self) -> None:
        self.assertEqual(baseline.MODES, reader.LIVE_MODES)
        self.assertEqual(tuple(baseline.OPTIONAL_STEPS), reader.STATIONARY_MODES)
        self.contact()
        for minute, mode in enumerate(reader.LIVE_MODES, 1):
            data = self.attempt(mode)
            if mode == "faults":
                data["provisional_results"]["provisional_stored_entries"][0]["description"] = (
                    "PRIVATE"
                )
            self.store(minute, data)
        before = {p: p.read_bytes() for p in self.folder.iterdir()}
        text = self.output(0)
        self.assertEqual(before, {p: p.read_bytes() for p in self.folder.iterdir()})
        for phrase in (
            "BMW basic part 7511570",
            "12.70 V",
            "Program MS430037 | calibration MS430037",
            "ZUSB candidate 7000000",
            "228 (0xE4) Mixture adaptation limit, bank 2",
            "shadow    0 reported",
            "Compare both banks",
            "Engine off at check",
            "VANOS comparison withheld at 0 RPM",
            "2026-01-01 12:01:00",
            "applicability remains unknown",
        ):
            self.assertIn(phrase, text)
        self.assertNotIn("actual - target", text)
        self.assertNotIn("Lambda integrators", text)
        self.assertNotIn("SI 11 01 03", text)

    def test_optional_samples_do_not_mask_a_failed_latest_attempt(self) -> None:
        self.contact()
        for minute, mode in enumerate(baseline.CORE_MODES, 1):
            self.store(minute, self.attempt(mode))
        self.assertEqual(self.output(0).count("No record since IDENT"), 4)
        self.store(6, self.attempt("snapshot"))
        self.assertIn("Additive", self.output(0))
        self.store(7, {"tool": reader.TOOL, "mode": "snapshot", "state": "incomplete"})
        text = self.output(1)
        self.assertIn("12:07:00  snapshot  Incomplete", text)
        self.assertNotIn("Additive", text)

    def test_ron_history_only_compares_adjacent_ron_attempts_since_ident(self) -> None:
        self.contact()
        self.store(1, self.attempt("ron"))
        self.store(2, self.attempt("check"))
        cable = Cable()
        cable.frames[Read.RON] = reply(b"\x00\x00")
        self.store(3, self.attempt("ron", cable))
        text = self.output(1)
        self.assertIn("RON factor 0.000000 | unitless, unverified", text)
        self.assertIn("Previous RON factor 0.500040 at 2026-01-01 12:01:00 UTC", text)
        self.assertIn("latest minus previous -0.500040", text)
        self.assertIn("No fuel grade inferred", text)
        self.assertNotIn("Ignition ", text)
        self.store(4, {"tool": reader.TOOL, "mode": "ron", "state": "incomplete"})
        self.assertNotIn("RON factor", self.output(1))
        self.store(5, self.attempt("ron"))
        self.assertIn("RON comparison unavailable", self.output(1))
        self.contact(6)
        self.store(7, self.attempt("ron"))
        self.assertIn("No earlier RON attempt since IDENT", self.output(1))

    def test_legacy_engine_and_ron_schema_checks(self) -> None:
        self.contact()
        data = self.attempt("check")
        data["version"] = "0.1.0"
        for field in (
            "coolant_outlet_C",
            "terminal15_V",
            "pressure_hPa",
            "fan_duty_pct",
            "ignition_crank_deg",
            "injection_bank1_ms",
            "load_mg_stroke",
            "nl2_V",
            "nl5_V",
        ):
            del data["provisional_results"]["engine"][field]
        self.store(1, data)
        self.assertNotIn("Coolant outlet", self.output(1))
        data["version"] = reader.VERSION
        self.store(1, data)
        self.assertIn("Cannot validate", self.output(2))
        self.store(1, self.attempt("check"))
        for invalid in (True, "PRIVATE", -0.01, 1.000065, float("nan"), float("inf")):
            with self.subTest(value=invalid):
                data = self.attempt("ron")
                data["provisional_results"]["ron_factor"] = invalid
                self.store(2, data)
                self.assertIn("Cannot validate", self.output(2))
        self.store(3, self.attempt("ron"))
        self.assertIn("RON comparison unavailable", self.output(1))

    def test_running_snapshot_signs_units_and_bank_order(self) -> None:
        self.contact()
        cable = Cable()
        engine = bytearray(cable.frames[Read.ENGINE][3:-1])
        engine[:2] = (750).to_bytes(2, "big")
        engine[10] = 180
        engine[23:27] = struct.pack(">HH", 33000, 31000)
        cable.frames[Read.ENGINE] = reply(bytes(engine))
        cable.frames[Read.VANOS] = reply(bytes([84, 80, 0, 0, 0, 0, 88, 80, 0, 0, 0, 0]))
        cable.frames[Read.TRIMS] = reply(struct.pack(">BHHHH", 0, 33018, 32000, 32518, 34000))
        self.store(1, self.attempt("snapshot", cable))
        self.store(2, self.attempt("idle"))
        text = self.output(1)
        for phrase in (
            "12:01:00  snapshot  Initial check 750 RPM | coolant 87.00 C",
            "intake (crank deg) | actual 91.500 | target 90.000 | actual - target +1.500",
            "exhaust (crank deg) | actual -93.000 | target -90.000 | actual - target -3.000",
            "Additive | B1 +1.000 ms | B2 -1.000 ms | B2 - B1 -2.000 ms",
            "Multiplicative | B1 -1.17% | B2 +1.88% | B2 - B1 +3.05 percentage points",
            "Lambda integrators at engine check | B1 +0.35% | B2 -2.70%",
            "Ignition +72.000 crank deg | injection B1 0.0000 ms",
            "Load 0.0000 mg/stroke | NL2 0.00000 V | NL5 0.00000 V",
            "12:02:00  idle      Initial check 0 RPM",
        ):
            self.assertIn(phrase, text)

    def test_idle_flags_and_sequential_adc_channels(self) -> None:
        self.contact()
        cable = Cable()
        cable.frames[Read.SWITCHES] = reply(b"\x51" + bytes(5))
        cable.frames[Read.IDLE] = reply(struct.pack(">hhh", -1000, 0, 1000) + bytes(20))
        self.store(1, self.attempt("idle", cable))
        cable = Cable()
        cable.frames[Read.PRE2] = reply(b"\x01\x00")
        cable.frames[Read.POST1] = reply(b"\x02\x00")
        cable.frames[Read.POST2] = reply(b"\x03\xff")
        self.store(2, self.attempt("oxygen", cable))
        text = self.output(1)
        self.assertIn("polarity unverified", text)
        self.assertIn("clutch set | brake_light clear | ac set | idle set", text)
        self.assertIn("base -1.526% | drive +0.000% | ac +1.526%", text)
        self.assertIn("PRE1 0.000 V | PRE2 1.250 V | POST1 2.500 V | POST2 4.995 V", text)
        self.assertIn("Switching cannot be assessed", text)

    def test_stationary_rpm_boundaries_and_new_contact(self) -> None:
        self.contact()
        for rpm in (500, 1200):
            data = self.attempt("snapshot")
            data["provisional_results"]["engine"]["rpm"] = rpm
            self.store(1, data)
            self.assertIn(f"{rpm} RPM", self.output(1))
        self.contact(2)
        self.assertNotIn("VANOS", self.output(1))

    def stored(self, *codes: int) -> Results:
        cable = Cable()
        cable.frames[Read.FAULT_COUNT] = reply(bytes([len(codes)]) + bytes(4))
        cable.frames[Read.STORED] = reply(
            bytes([len(codes)]) + b"".join(bytes([code]) + bytes(9) for code in codes)
        )
        return self.attempt("faults", cable)

    def test_compare_unique_stored_codes_across_dates_separately_from_shadow(self) -> None:
        self.contact()
        earlier = self.stored(236, 18, 18)
        earlier["provisional_results"]["provisional_stored_entries"][0]["description"] = "PRIVATE"
        self.store(1, earlier)
        self.store(2, self.attempt("shadow"))
        self.store(1441, self.stored(65, 18))
        before = {p: p.read_bytes() for p in self.folder.iterdir()}
        text = self.output(1)
        self.assertIn("Previous stored read 2026-01-01 12:01:00", text)
        self.assertIn("Both | 18 (0x12)\n", text)
        self.assertIn("Previous only | 236 (0xEC)", text)
        self.assertIn("Latest only | 65 (0x41)", text)
        self.assertIn("Cannot infer recurrence", text)
        self.assertNotIn("SI 11 01 03", text)
        self.assertEqual(before, {p: p.read_bytes() for p in self.folder.iterdir()})

    def test_empty_stored_reads_and_new_ident(self) -> None:
        self.contact()
        self.store(1, self.stored(18))
        self.assertIn("No earlier stored attempt since IDENT", self.output(1))
        self.store(2, self.stored())
        text = self.output(1)
        self.assertIn("faults    0 reported", text)
        self.assertIn("Previous only | 18 (0x12)", text)
        self.assertIn("Latest only | none", text)
        self.store(3, self.stored())
        self.assertIn("Both | none", self.output(1))
        self.assertNotIn("0x12", self.output(1))
        self.store(4, self.stored(65, 18))
        self.assertIn("Latest only | 18 (0x12), 65 (0x41)", self.output(1))
        self.contact(5)
        self.store(6, self.stored())
        self.assertIn("No earlier stored attempt since IDENT", self.output(1))
        self.assertNotIn("0x12", self.output(1))

    def test_unusable_previous_stored_attempt_prevents_comparison_without_fallback(self) -> None:
        self.contact()
        for minute, mode in enumerate(baseline.CORE_MODES, 1):
            self.store(minute, self.attempt(mode))
        self.store(7, self.stored())
        for keys, value in (
            (["state"], "incomplete"),
            (["exit_code"], True),
            (["error"], "PRIVATE"),
            (["utc_end"], "2026-01-01T12:05:59+00:00"),
            (["utc_end"], "2026-01-01T12:07:00+00:00"),
            (["utc_end"], "2026-01-01T12:07:01+00:00"),
            (["utc_end"], "2026-01-01T12:06:01"),
            (["steps", 3, "reply_length"], 14),
            (["provisional_results", "ident", "hardware_index"], "99"),
            (["provisional_results", "stored_count"], 0),
            (["provisional_results", "provisional_stored_entries", 0, "code"], "18"),
            (["provisional_results", "provisional_stored_entries", 0, "hex"], "PRIVATE"),
        ):
            with self.subTest(keys=keys, value=value):
                previous = self.stored(18)
                target = previous
                for key in keys[:-1]:
                    target = target[key]
                target[keys[-1]] = value
                self.store(6, previous)
                text = self.output(0)
                self.assertIn("faults    0 reported", text)
                self.assertIn("Stored comparison unavailable", text)
                self.assertNotIn("0x12", text)
                self.assertNotIn("0xE4", text)
        self.store(8, {"tool": reader.TOOL, "mode": "faults", "state": "incomplete"})
        self.assertNotIn("Previous stored read", self.output(1))

    def test_fault_hints_come_only_from_local_maps(self) -> None:
        self.contact()
        cable = Cable()
        codes = [236, 104, 38, 244, 255]
        cable.frames[Read.FAULT_COUNT] = reply(bytes([len(codes), 0, 0, 0, 0]))
        cable.frames[Read.STORED] = reply(b"".join(bytes([n, 64]) + bytes(8) for n in codes))
        data = self.attempt("faults", cable)
        for entry in data["provisional_results"]["provisional_stored_entries"]:
            entry["description"] = "\x1b[2JPRIVATE"
        self.store(1, data)
        text = self.output(1)
        self.assertIn("236 | Check fault conditions and software against SI 11 01 03", text)
        self.assertNotIn("235", text)
        self.assertIn("Compare intake and exhaust", text)
        self.assertIn("Compare switch flags", text)
        self.assertIn("Cross-check crankshaft", text)
        self.assertIn("255 (0xFF) unmapped", text)
        self.assertIn("Active status unknown", text)
        self.assertNotIn("\x1b", text)

    def test_no_fallback_across_contacts_or_failures(self) -> None:
        self.contact()
        self.store(1, self.attempt("software"))
        self.contact(2)
        self.store(3, self.attempt("faults"))
        self.store(
            4, {"tool": reader.TOOL, "mode": "faults", "state": "incomplete", "error": "PRIVATE"}
        )
        text = self.output(1)
        self.assertIn("No record since IDENT", text)
        self.assertIn("Incomplete or failed", text)
        self.assertNotIn("0 reported", text)
        self.assertNotIn("MS430037", text)
        self.assertNotIn("0xE4", text)
        self.contact(5, success=False)
        self.assertNotIn("7511570", self.output(1))

    def test_hours_only_compare_ordered_non_boundary_counters(self) -> None:
        self.contact()
        for last, now, expected in (
            (258, 515, "difference 25.7 h"),
            (20, 20, "difference 0.0 h"),
            (0, 10, "difference unavailable"),
            (10, 0xFFFF, "difference unavailable"),
            (51, 49, "difference unavailable"),
        ):
            cable = Cable()
            cable.frames[Read.FAULT_COUNT] = reply(struct.pack(">BHH", 0, last, now))
            self.store(1, self.attempt("faults", cable))
            self.assertIn(expected, self.output(1))
        data = self.attempt("faults")
        counters = data["provisional_results"]["provisional_operating_hours"]
        for wrong in (True, "PRIVATE", 1.01, float("nan"), -1, 6553.6):
            counters["now"] = wrong
            self.store(1, data)
            self.assertIn("Cannot validate", self.output(2))
        del data["provisional_results"]["provisional_operating_hours"]
        for old in ("0.1.0", "0.2.0"):
            self.store(1, data | {"version": old})
            self.assertNotIn("Operating hours", self.output(1))

    def test_unsupported_shadow_length_stays_unknown(self) -> None:
        self.contact()
        for minute, mode in enumerate(baseline.CORE_MODES, 1):
            self.store(minute, self.attempt(mode))
        data = self.attempt("shadow")
        data.update(version="0.3.0", state="incomplete", exit_code=1, error="PRIVATE")
        del data["provisional_results"]["provisional_shadow_entries"]
        data["steps"][2]["reply_length"] = 60
        path = self.store(6, data)
        before = path.read_bytes()
        text = self.output(1)
        self.assertIn("60 bytes", text)
        self.assertIn("Shadow fault count unknown", text)
        self.assertNotIn("shadow    0 reported", text)
        self.assertIn("0xE4", text)
        self.assertEqual(path.read_bytes(), before)

        for length in (0, 4, 5, 15, 65, 256, -1, True, 60.0, "PRIVATE", None):
            with self.subTest(length=length):
                data["steps"][2]["reply_length"] = length
                self.store(6, data)
                self.assertIn("Incomplete or failed", self.output(1))

        data["steps"][2]["reply_length"] = 60
        for target, key, value in (
            (data, "version", "unknown"),
            (data, "mode", "faults"),
            (data, "exit_code", True),
            (data, "steps", []),
            (data["steps"][1], "validated", False),
            (data["steps"][2], "read", "PRIVATE"),
            (data["provisional_results"], "ident", {}),
            (data["provisional_results"], "provisional_shadow_entries", []),
        ):
            with self.subTest(key=key), patch.dict(target, {key: value}):
                self.store(6, data)
                self.assertIn("Incomplete or failed", self.output(1))

    def test_kept_shadow_reply_is_reported_but_never_displayed(self) -> None:
        self.contact()
        cable = Cable()
        cable.frames[Read.SHADOW] = reply(bytes([0xAB]) * 56)
        data = self.attempt("shadow")
        del data["provisional_results"]["provisional_shadow_entries"]
        with self.assertRaises(ReadError):
            shadow(cable.frames.__getitem__, data["provisional_results"])
        data["steps"][2]["reply_length"] = 60
        data.update(state="incomplete", exit_code=1)
        self.store(1, data)
        text = self.output(1)
        self.assertIn("60 bytes", text)
        self.assertIn("Do not repeat the read", text)
        self.assertNotIn("ab ab", text.lower())
        with redirect_stdout(io.StringIO()):
            self.assertEqual(workshop.main([]), 1)
        (report,) = (self.folder.parent / "workshop" / "reports").glob("*.csv")
        report_text = report.read_text(encoding="utf-8-sig")
        self.assertIn("Skuggminne;Råsvar;Sparat privat för avkodning;", report_text)
        self.assertNotIn("ab ab", report_text.lower())

        results = data["provisional_results"]
        for wrong in ("ab" * 55, "ab" * 55 + "a", "PRIVATE", None, 5):
            with (
                self.subTest(wrong=wrong),
                patch.dict(results, {"undecoded_shadow_payload": wrong}),
            ):
                self.store(1, data)
                self.assertIn("Incomplete or failed", self.output(1))
        del results["undecoded_shadow_payload"]
        self.store(1, data)
        self.assertIn("Incomplete or failed", self.output(1))

    def test_saved_shadow_reason_must_match_local_parser(self) -> None:
        self.contact()
        data = self.attempt("shadow")
        data.update(state="incomplete", exit_code=1)
        results = data["provisional_results"]
        del results["provisional_shadow_entries"]
        for payload, issue, expected in (
            (b"", "missing_prefix", "missing count"),
            (b"\x01", "count_mismatch", "count and page disagree"),
            (b"\x01" + bytes(10), "invalid_location", "invalid fault location"),
            (b"\x01" + bytes(10), "count_mismatch", "Incomplete or failed"),
            (b"\x00", "count_mismatch", "Incomplete or failed"),
            (b"\x01\x12" + bytes(9), "invalid_location", "Incomplete or failed"),
            (bytes(56), "count_mismatch", "Incomplete or failed"),
        ):
            with self.subTest(length=len(payload), issue=issue):
                results.update(
                    shadow_issue=issue,
                    undecoded_shadow_payload=payload.hex(" "),
                    shadow_checksum=reply(payload)[-1],
                )
                data["steps"][2]["reply_length"] = len(payload) + 4
                self.store(1, data)
                text = self.output(1)
                self.assertIn(expected, text)
                self.assertNotIn("18 (0x12)", text)
                self.assertNotIn("0 reported", text)
                if expected == "Incomplete or failed" or not payload:
                    self.assertNotIn("Reply kept", text)

    def rejected_page(self, payload: bytes) -> Results:
        data = self.attempt("shadow")
        data.update(state="incomplete", exit_code=1)
        result = data["provisional_results"]
        del result["provisional_shadow_entries"]
        with self.assertRaises(ReadError):
            shadow({Read.SHADOW: reply(payload)}.__getitem__, result)
        data["steps"][2]["reply_length"] = len(payload) + 4
        return data

    def test_shadow_hypotheses_are_private_and_never_promote_the_attempt(self) -> None:
        self.contact()
        self.assertIn("No shadow attempt", self.output(1, "--shadow-layout"))
        for prefix, fits in ((5, 2), (6, 1), (0, 0), (255, 0)):
            with self.subTest(prefix=prefix):
                data = self.rejected_page(bytes([prefix]) + bytes([171]) * 55)
                path = self.store(1, data)
                before = path.read_bytes()
                text = self.output(1, "--shadow-layout")
                self.assertEqual(text.count("| fits"), fits)
                self.assertIn("Shadow fault count unknown", text)
                self.assertIn("Hypotheses only", text)
                for marker in ("ab ab", "shadow_checksum", "0xAB", "reported", "171"):
                    self.assertNotIn(marker, text)
                self.assertNotIn("Hypotheses", self.output(1))
                self.assertEqual(path.read_bytes(), before)
        self.store(2, self.attempt("shadow"))
        self.assertIn("Standard layout accepted", self.output(0, "--shadow-layout"))
        self.contact(3)
        self.assertIn("No shadow attempt", self.output(1, "--shadow-layout"))
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            baseline.main(["--shadow-layout", "--battery"])

    def test_shadow_requires_matching_checksum_and_engine(self) -> None:
        self.contact()
        data = self.rejected_page(bytes([5]) + bytes(55))
        results = data["provisional_results"]
        for target, key, wrong in (
            (results, "shadow_checksum", results["shadow_checksum"] ^ 1),
            (results, "shadow_checksum", True),
            (results, "undecoded_shadow_payload", (bytes([6]) + bytes(55)).hex(" ")),
            (results, "ident", {}),
            (results["engine"], "rpm", 1),
            (results["engine"], "supply_V", 11.99),
            (results, "shadow_issue", "count_mismatch"),
            (data["steps"][2], "validated", False),
        ):
            with self.subTest(key=key), patch.dict(target, {key: wrong}):
                self.store(1, data)
                self.assertIn("Layout not evaluated", self.output(1, "--shadow-layout"))
                self.assertNotIn("Reply kept", self.output(1))
        del results["shadow_checksum"]
        self.store(1, data)
        self.assertIn("No validated rejection", self.output(1, "--shadow-layout"))
        for version in ("0.4.0", "0.4.1"):
            self.store(1, data | {"version": version})
            self.assertIn("Layout not evaluated", self.output(1, "--shadow-layout"))
            self.assertIn("Reply kept", self.output(1))
        self.store(1, self.rejected_page(bytes([2]) + bytes(10)))
        self.assertIn("Other rejection reason", self.output(1, "--shadow-layout"))

    def test_condition_coverage_and_precision(self) -> None:
        self.assertEqual(set(CONDITIONS), set(FAULT_NAMES))
        for code, keys in CONDITIONS.items():
            with self.subTest(code=code):
                self.assertEqual(len(set(keys)), 4)
                samples = [fault_conditions(code, [x] * 4) for x in range(256)]
                for key in keys:
                    label = baseline.CONDITION_LABELS[key]
                    places = workshop.CONDITIONS[key][2]
                    self.assertEqual(len({label.format(row[key]) for row in samples}), 256)
                    self.assertEqual(len({f"{row[key]:.{places}f}" for row in samples}), 256)

    def test_precat_precision_in_swedish_export(self) -> None:
        self.contact()
        cable = Cable()
        cable.frames[Read.STORED] = reply(bytes([236, 0, 1, 0, 1, 3, 10, 1, 0, 0]))
        self.store(1, self.attempt("faults", cable))
        self.assertIn("pre-cat min 0.005 V | pre-cat max 0.015 V", self.output(1))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(workshop.main([]), 1)
        (report,) = (self.folder.parent / "workshop" / "reports").glob("*.csv")
        with report.open(encoding="utf-8-sig", newline="") as stream:
            rows = [row[2:] for row in csv.reader(stream, delimiter=";")]
        self.assertIn(
            ["Minsta sondspänning före katalysator när felet sparades", "0,005", "V"], rows
        )
        self.assertIn(["VLS-cykelkvot när felet sparades", "0,0039", ""], rows)

    def stored_fault(self, last: int, now: int, hours: int) -> Results:
        cable = Cable()
        cable.frames[Read.FAULT_COUNT] = reply(struct.pack(">BHH", 1, last, now))
        entry = bytes([18, 0x60, 3, 40, 25, 2, 0xA4, 136]) + hours.to_bytes(2, "big")
        cable.frames[Read.STORED] = reply(b"\x01" + entry)
        return self.attempt("faults", cable)

    def test_fault_time_is_checked_against_the_counters(self) -> None:
        self.contact()
        for last, now, hours, expected in (
            (51000, 51400, 51321, "recorded at 5132.1 h (7.9 h before this read)"),
            (51321, 51321, 51321, "recorded at 5132.1 h (0.0 h before this read)"),
            (0, 51400, 51321, "field unverified"),
            (51000, 65535, 51321, "field unverified"),
            (51322, 51400, 51321, "field unverified"),
            (51000, 51320, 51321, "field unverified"),
            (0, 51400, 0, "field unverified"),
            (0, 0xFFFF, 0xFFFF, "field unverified"),
        ):
            with self.subTest(last=last, now=now, hours=hours):
                self.store(1, self.stored_fault(last, now, hours))
                self.assertIn(expected, self.output(1))
        text = self.output(1)
        self.assertIn("Frequency 3 | logistic counter 40", text)
        self.assertIn("speed 800 RPM | engine state 2 (raw) | oil 82.5 C | supply 13.87 V", text)

    def test_fault_details_in_csv_and_legacy_records(self) -> None:
        self.contact()
        reports = self.folder.parent / "workshop" / "reports"
        for index, (last, version) in enumerate(
            ((51000, "0.4.0"), (51322, "0.4.0"), (51000, "0.3.0"), (0, reader.VERSION))
        ):
            data = self.stored_fault(last, 51400, 51321)
            data["version"] = version
            if version == "0.3.0":
                for key in ("frequency", "logistic_counter", "condition_bytes", "operating_hours"):
                    del data["provisional_results"]["provisional_stored_entries"][0][key]
                self.store(1, data)
                self.assertNotIn("Frequency", self.output(1))
            self.store(1, data)
            before = set(reports.glob("*.csv"))
            with redirect_stdout(io.StringIO()):
                self.assertEqual(workshop.main([]), 1)
            (report,) = set(reports.glob("*.csv")) - before
            text = report.read_text(encoding="utf-8-sig")
            self.assertIn("18 (0x12)", text)
            self.assertEqual("felet sparades, preliminär;5132,1;h" in text, index != 2)
            self.assertEqual("Varvtal när felet sparades;800;varv/min" in text, index != 2)
            self.assertEqual("Kontroll av feltiden" in text, index in (1, 3))
            self.assertEqual(
                "Drifttid från felpost till avläsning, preliminär;7,9;h" in text, index == 0
            )

    def test_invalid_fault_details_stop_the_report(self) -> None:
        self.contact()
        for key, wrong in (
            ("frequency", 256),
            ("logistic_counter", True),
            ("operating_hours", 1.01),
            ("operating_hours", "PRIVATE"),
            ("condition_bytes", [1, 2, 3]),
            ("condition_bytes", [1, 2, 3, "PRIVATE"]),
        ):
            with self.subTest(key=key, wrong=wrong):
                data = self.stored_fault(51000, 51400, 51321)
                data["provisional_results"]["provisional_stored_entries"][0][key] = wrong
                self.store(1, data)
                self.assertIn("Cannot validate", self.output(2))

    def test_zero_stored_and_nonempty_shadow(self) -> None:
        self.contact()
        cable = Cable()
        cable.frames[Read.FAULT_COUNT] = reply(bytes(5))
        self.store(1, self.attempt("faults", cable))
        cable = Cable()
        cable.frames[Read.SHADOW] = reply(b"\x01\xec" + bytes(9))
        self.store(2, self.attempt("shadow", cable))
        text = self.output(1)
        self.assertIn("faults    0 reported", text)
        self.assertIn("shadow    1 reported | 236 (0xEC)", text)
        self.assertIn("Check stored memory separately", text)
        self.assertNotIn("SI 11 01 03", text)

    def test_reference_slot_wins_over_history(self) -> None:
        self.contact()
        cable = Cable()
        cable.frames[Read.REFERENCES] = references(0x3C40 + 46)
        cable.frames[Read.UIF01] = slot(7_512_206)
        cable.frames[Read.UIF02] = slot(7_000_123)
        self.store(1, self.attempt("assembly", cable))
        text = self.output(1)
        self.assertIn("7000123 (UIF slot 2", text)
        self.assertIn("UIF software number 7000124 (unconfirmed)", text)
        self.assertNotIn("7512206", text)
        self.assertNotIn("7512207", text)
        self.assertNotIn("July 2007", text)

    def test_public_uif_examples_through_synthetic_transport(self) -> None:
        # Published MS43 wiki UIF examples. The filler and frames are synthetic.
        # The four-byte service number between SOFT and ASM must never be shown.
        self.contact()
        for fields, soft, service, assembly in (
            ("00733E70 A55A 00727F66 00733E6C", 7552624, 7503718, 7552620),
            ("007322B7 5AA5 00728BF9 007322B6", 7545527, 7506937, 7545526),
        ):
            with self.subTest(assembly=assembly):
                cable = Cable()
                cable.frames[Read.UIF01] = reply(bytes.fromhex(fields))
                data = self.attempt("assembly", cable)
                self.assertEqual(data["steps"][-1]["reply_length"], 18)
                self.store(1, data)
                text = self.output(1)
                self.assertIn(f"ZUSB candidate {assembly} (UIF slot 1, unconfirmed)", text)
                self.assertIn(f"UIF software number {soft} (unconfirmed)", text)
                self.assertNotIn(str(service), text)

    def test_uif_transport_and_field_failures(self) -> None:
        valid = slot(7_000_123)
        for invalid in (
            valid[:-1],
            valid[:-1] + bytes([valid[-1] ^ 1]),
            b"\x13" + valid[1:],
            reply(valid[3:-1] + b"\x00"),
            reply(bytes(4) + valid[7:-1]),
            reply(valid[3:13] + b"\xff" * 4),
        ):
            with self.subTest(frame=invalid):
                cable = Cable()
                cable.frames[Read.UIF01] = invalid
                with self.assertRaises(ReadError):
                    self.attempt("assembly", cable)

    def test_history_note_is_specific_to_the_referenced_assembly(self) -> None:
        self.contact()
        self.store(1, self.attempt("software"))
        cable = Cable()
        # Public historical ZB with a deliberately unrelated synthetic SOFT.
        cable.frames[Read.UIF01] = reply(slot(7_000_000)[3:13] + slot(7_512_206)[13:17])
        self.store(2, self.attempt("assembly", cable))
        text = self.output(1)
        self.assertIn("ZUSB candidate 7512206", text)
        self.assertIn("UIF software number 7000001", text)
        self.assertIn("July 2007", text)
        self.assertIn("Pairing unverified", text)
        self.assertNotIn("7545670", text)
        self.store(3, {"tool": reader.TOOL, "mode": "assembly", "state": "incomplete"})
        text = self.output(1)
        self.assertNotIn("July 2007", text)
        self.assertNotIn("7512206", text)
        self.assertNotIn("7000001", text)
        # The same public number in SOFT alone must not trigger the history note.
        cable = Cable()
        cable.frames[Read.UIF01] = slot(7_512_205)
        self.store(4, self.attempt("assembly", cable))
        self.assertNotIn("July 2007", self.output(1))

    def test_multiple_dates_are_explicit_and_unrelated_files_stay_out(self) -> None:
        self.contact()
        (self.folder / "simulation.json").write_text("PRIVATE", encoding="utf-8")
        self.store(1441, self.attempt("software"))
        text = self.output(1)
        self.assertIn("Multiple UTC dates", text)
        self.assertIn("2026-01-02 12:01:00", text)
        self.assertIn("No record since IDENT", text)

    def test_reject_renamed_or_linked_records(self) -> None:
        self.contact()
        path = self.store(1, self.attempt("software"))
        renamed = path.rename(path.with_name(path.name.replace("-e46", "-copy-e46")))
        self.assertIn("Cannot validate", self.output(2))
        renamed.rename(path)
        with patch.object(Path, "is_symlink", return_value=True):
            self.assertIn("Cannot validate", self.output(2))

    def test_invalid_complete_attempt_suppresses_report(self) -> None:
        self.contact()
        self.store(1, self.attempt("assembly"))
        for mode, keys, value in (
            ("software", ["version"], "unknown"),
            ("software", ["utc_end"], "2099-01-01T12:15:00+00:00"),
            ("software", ["utc_start"], "2026-01-01T12:02:00"),
            ("software", ["exit_code"], False),
            ("software", ["steps", 1, "read"], "PRIVATE"),
            ("software", ["steps", 0, "validated"], False),
            ("software", ["steps", 2, "reply_length"], 9),
            ("software", ["provisional_results", "ident", "hardware_index"], "99"),
            ("software", ["provisional_results", "program_version"], "PRIVATE"),
            ("software", ["provisional_results", "calibration_version"], "MS430069"),
            ("check", ["provisional_results", "engine", "supply_V"], "PRIVATE"),
            ("assembly", ["provisional_results", "referenced_slot"], 2),
            (
                "assembly",
                ["provisional_results", "records_newest_first", 0, "software_number"],
                True,
            ),
            (
                "assembly",
                ["provisional_results", "records_newest_first", 0, "assembly_candidate"],
                "PRIVATE",
            ),
            ("faults", ["provisional_results", "stored_count"], 0),
            ("shadow", ["provisional_results", "provisional_shadow_entries"], {}),
            ("check", ["provisional_results", "engine", "rpm"], 750),
            ("snapshot", ["provisional_results", "engine", "rpm"], 499),
            ("ron", ["version"], "0.1.0"),
            ("ron", ["steps", 2, "reply_length"], 7),
            ("ron", ["steps", 2, "read"], "ENGINE"),
            ("ron", ["provisional_results", "engine", "rpm"], 750),
            ("check", ["provisional_results", "engine", "terminal15_V"], True),
            ("snapshot", ["provisional_results", "engine", "nl2_V"], float("inf")),
            ("idle", ["provisional_results", "engine", "rpm"], 1201),
            ("oxygen", ["provisional_results", "engine", "speed_kmh"], 1),
            ("snapshot", ["steps", 2, "read"], "TRIMS"),
            ("idle", ["steps", 3, "reply_length"], 29),
            ("oxygen", ["steps", 4, "read"], "POST2"),
            ("snapshot", ["provisional_results", "engine", "coolant_C"], float("inf")),
            ("snapshot", ["provisional_results", "vanos_crank_degrees", "exhaust_actual"], 60),
            ("snapshot", ["provisional_results", "adaptations", "additive_bank1_ms"], True),
            ("snapshot", ["provisional_results", "adaptations", "multiplicative_bank2_pct"], 51),
            ("idle", ["provisional_results", "switch_bits", "clutch"], 1),
            ("idle", ["provisional_results", "idle_adaptation_pct", "ac"], "PRIVATE"),
            ("oxygen", ["provisional_results", "sequential_oxygen_adc_V", "PRE1"], 5),
            ("oxygen", ["provisional_results", "sequential_oxygen_adc_V", "POST2"], float("nan")),
        ):
            with self.subTest(mode=mode, keys=keys):
                data = self.attempt(mode)
                target = data
                for key in keys[:-1]:
                    target = target[key]
                target[keys[-1]] = value
                self.store(2, data)
                self.assertNotIn("7000000", self.output(2))

    def test_corruption_and_ambiguous_time_stop_report(self) -> None:
        self.contact()
        self.store(1, self.attempt("faults"))
        path = self.store(2, self.attempt("faults"))
        for content in ('{"PRIVATE":', " " * 32769, '{"mode":"faults","mode":"shadow"}'):
            path.write_text(content, encoding="utf-8")
            self.assertNotIn("0xE4", self.output(2))
        path.unlink()
        self.contact(1)
        self.assertIn("Cannot validate", self.output(2))
