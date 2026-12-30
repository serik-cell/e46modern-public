"""Use only e46modern test doubles in a temporary directory."""

import json
import unittest
from unittest.mock import patch

import e46_workshop
from snapshot import snapshot

from tests import test_baseline


class ViewTests(unittest.TestCase):
    def setUp(self):
        self.logs = test_baseline.BaselineTests()
        self.addCleanup(self.logs.doCleanups)
        self.logs.setUp()

    def current(self):
        result = snapshot(e46_workshop)
        self.assertNotIn("PRIVATE", json.dumps(result))
        return {g["mode"]: g for g in result["groups"]}

    def test_partial_and_changed_export(self):
        self.assertEqual(snapshot(e46_workshop), {"state": "empty"})
        self.logs.contact()
        old = snapshot(e46_workshop)["token"]
        self.logs.store(1, self.logs.attempt("check"))
        self.assertEqual(snapshot(e46_workshop, old)["state"], "changed")
        self.assertFalse((self.logs.folder.parent / "workshop").exists())
        info = snapshot(e46_workshop)
        saved = snapshot(e46_workshop, info["token"])
        self.assertTrue(saved["partial"])
        self.assertTrue(
            (self.logs.folder.parent / "workshop" / "reports" / saved["file"]).is_file()
        )

    def test_attempts(self):
        self.logs.contact()
        self.logs.store(1, self.logs.attempt("check"))
        self.assertEqual(self.current()["check"]["state"], "complete")
        self.logs.store(
            2, dict(self.logs.attempt("check"), state="incomplete", exit_code=1, error="PRIVATE")
        )
        self.assertEqual(self.current()["check"]["state"], "incomplete")
        self.assertNotIn("DME-spänning", str(self.current()["check"]))
        self.logs.contact(3)
        self.assertEqual(self.current()["check"]["state"], "missing")
        self.logs.contact(4, False)
        with self.assertRaises((ValueError, e46_workshop.ReadError)):
            self.current()

    def test_values(self):
        self.logs.contact()
        for i, mode in enumerate(e46_workshop.LABELS, 1):
            self.logs.store(i, self.logs.attempt(mode))
        groups = self.current()
        self.assertIn("ZUSB-kandidat, obekräftad", str(groups["assembly"]))
        self.assertNotIn("undecoded_shadow_payload", str(groups))
        self.assertFalse(snapshot(e46_workshop)["partial"])
        with patch.object(
            e46_workshop, "workshop_rows", return_value=([("", "", "", "=PRIVATE", "")], 0)
        ):
            with self.assertRaises(ValueError):
                self.current()

    def test_prior_period_and_incomplete_attempt_are_not_current(self):
        self.logs.contact()
        self.logs.store(1, self.logs.stored_fault(51000, 51400, 51321))
        bad = self.logs.stored_fault(51000, 51400, 51321)
        bad.update(state="incomplete", exit_code=1, error="PRIVATE")
        self.logs.store(2, bad)
        self.logs.contact(3)
        info = snapshot(e46_workshop)
        self.assertNotIn("PRIVATE", json.dumps(info))
        self.assertFalse(info["history"]["limited"])
        new, older = info["history"]["periods"]
        self.assertEqual(new["attempts"], [])
        latest, first = older["attempts"]
        self.assertEqual(latest["state"], "incomplete")
        self.assertNotIn("codes", latest)
        self.assertIn("volts", latest)
        self.assertEqual(first["codes"], [18])
        self.assertEqual(self.current()["faults"]["state"], "missing")
        saved = snapshot(e46_workshop, info["token"])
        self.assertNotIn(
            "18 (0x12)",
            (self.logs.folder.parent / "workshop" / "reports" / saved["file"]).read_text(
                encoding="utf-8-sig"
            ),
        )

    def test_invalid_prior_ident_cuts_history(self):
        self.logs.contact()
        self.logs.store(1, self.logs.attempt("check"))
        self.logs.contact(2, False)
        self.logs.contact(3)
        self.logs.store(4, self.logs.attempt("check"))
        info = snapshot(e46_workshop)
        self.assertTrue(info["history"]["limited"])
        self.assertEqual(len(info["history"]["periods"]), 1)
        self.assertEqual(self.current()["check"]["state"], "complete")

    def test_different_ident_is_a_boundary(self):
        from tests.test_ms43_reads import FAKE_IDENT, reply

        path = self.logs.contact()
        record = json.loads(path.read_text())
        record["response"] = reply(FAKE_IDENT[3:-1].replace(b"0102", b"1102")).hex()
        self.assertNotEqual(
            e46_workshop.reader.validate_saved_ident(record)["ident"]["hardware_index"], "01"
        )
        path.write_text(json.dumps(record))
        self.logs.contact(1)
        info = snapshot(e46_workshop)
        self.assertTrue(info["history"]["limited"])
        self.assertEqual(len(info["history"]["periods"]), 1)

    def test_truncation(self):
        for i in range(4):
            self.logs.contact(i)
        info = snapshot(e46_workshop)
        self.assertTrue(info["history"]["limited"])
        self.assertEqual(len(info["history"]["periods"]), 3)
        for i in range(4, 45):
            self.logs.store(i, self.logs.attempt("ron"))
        info = snapshot(e46_workshop)
        self.assertTrue(info["history"]["limited"])
        periods = info["history"]["periods"]
        self.assertEqual(len(periods), 1)
        self.assertEqual(len(periods[0]["attempts"]), 40)
        self.assertEqual(periods[0]["attempts"][0]["ron"], 0.500040)

    def test_no_partial_data_except_checked_voltage(self):
        self.logs.contact()
        bad = self.logs.attempt("shadow")
        bad.update(state="incomplete", exit_code=1, error="PRIVATE")
        bad["provisional_results"]["undecoded_shadow_payload"] = "PRIVATE"
        self.logs.store(1, bad)
        bad["steps"][1]["validated"] = False
        self.logs.store(2, bad)
        bad["steps"] = []
        bad.update(exit_code=2)
        self.logs.store(3, bad)
        info = snapshot(e46_workshop)
        self.assertNotIn("PRIVATE", json.dumps(info))
        stopped, unvalidated, partial = info["history"]["periods"][0]["attempts"]
        self.assertIn("volts", partial)
        self.assertNotIn("volts", unvalidated)
        self.assertNotIn("volts", stopped)
        self.assertEqual(stopped["state"], "stopped")

    def test_overlapping_attempts_drop_period_without_damaging_summary(self):
        self.logs.contact()
        self.logs.store(
            1,
            dict(self.logs.attempt("check"), utc_end=self.logs.start.replace(minute=3).isoformat()),
        )
        self.logs.store(2, self.logs.attempt("check"))
        info = snapshot(e46_workshop)
        self.assertEqual(info["history"], {"periods": [], "limited": True})
        self.assertEqual(self.current()["check"]["state"], "complete")

    def test_temperatures_require_three_real_numbers_and_validated_engine(self):
        self.logs.contact()
        for i, bad in enumerate((True, None, "1,5", 155.1, float("nan")), 1):
            attempt = self.logs.attempt("software")
            attempt["provisional_results"]["engine"]["oil_C"] = bad
            self.logs.store(i, attempt)
        attempt = self.logs.attempt("software")
        attempt["provisional_results"]["engine"]["oil_C"] = 0.0
        self.logs.store(6, attempt)
        self.logs.store(7, dict(attempt, state="incomplete", exit_code=1))
        attempt["steps"][1]["validated"] = False
        self.logs.store(8, dict(attempt, state="incomplete", exit_code=1))
        rows = snapshot(e46_workshop)["history"]["periods"][0]["attempts"]
        self.assertNotIn("temperatures", rows[0])
        self.assertEqual(rows[1]["temperatures"][1], 0)
        self.assertEqual(rows[2]["temperatures"][1], 0)
        for row in rows[3:]:
            self.assertNotIn("temperatures", row)
            self.assertIn("volts", row)

    def test_snapshots_cannot_mix_banks_or_assess_cams_at_zero(self):
        self.logs.contact()
        attempt = self.logs.attempt("snapshot")
        result = attempt["provisional_results"]
        result["adaptations"].update(
            additive_bank1_ms=-0.104,
            additive_bank2_ms=0.0,
            multiplicative_bank1_pct=2.10,
            multiplicative_bank2_pct=-0.50,
        )
        self.logs.store(1, attempt)
        result["engine"]["rpm"] = 750
        result["vanos_crank_degrees"].update(exhaust_actual=-80.25, exhaust_target=-78.0)
        self.logs.store(2, attempt)
        self.logs.store(3, dict(attempt, state="incomplete", exit_code=1))
        failed, on, off = snapshot(e46_workshop)["history"]["periods"][0]["attempts"]
        self.assertNotIn("snapshot", failed)
        self.assertNotIn("temperatures", on)
        self.assertNotIn("integrators", off["snapshot"])
        self.assertNotIn("exhaust", off["snapshot"])
        self.assertEqual(off["snapshot"]["additive"], [-0.104, 0])
        self.assertEqual(on["snapshot"]["multiplicative"], [2.10, -0.5])
        self.assertEqual(on["snapshot"]["exhaust"], [-80.25, -78.0])
        self.assertIn("integrators", on["snapshot"])

    def mark_reference(self):
        self.logs.contact()
        old = self.logs.store(1, self.logs.stored_fault(51000, 51400, 51321))
        marker = self.logs.folder.parent / "fault-reference.txt"
        marker.write_text(old.name.split("-", 1)[0], encoding="ascii")
        return marker

    def test_exact_reference_same_day_and_multiple_codes(self):
        from tests.test_ms43_cli import Cable, Read, reply

        marker = self.mark_reference()
        code1 = bytes([7]) + bytes(9)
        code2 = bytes([18]) + bytes(9)
        cable = Cable()
        cable.frames[Read.FAULT_COUNT] = reply(bytes([3]) + bytes(4))
        cable.frames[Read.STORED] = reply(b"\x03" + code1 + code2 + code2)
        self.logs.store(2, self.logs.attempt("faults", cable))
        result = snapshot(e46_workshop)
        new, old = result["history"]["periods"][0]["attempts"]
        self.assertTrue(old["original"])
        self.assertNotIn("original", new)
        self.assertEqual(new["codes"], [7, 18])
        self.assertEqual(new["count"], 3)
        self.assertNotIn(marker.read_text(), json.dumps(result))

    def test_reference_never_falls_back_or_promotes_failed_read(self):
        marker = self.mark_reference()
        self.logs.store(2, dict(self.logs.attempt("faults"), state="incomplete", exit_code=1))
        self.logs.contact(3)
        new, previous = snapshot(e46_workshop)["history"]["periods"]
        self.assertFalse(new["attempts"])
        failed, original = previous["attempts"]
        self.assertTrue(original["original"])
        self.assertNotIn("codes", failed)
        marker.write_text("invalid")
        result = snapshot(e46_workshop)
        self.assertNotIn("original", json.dumps(result))
        self.assertEqual(result["state"], "ok")

    def test_reference_requires_expected_code_and_valid_history(self):
        self.mark_reference()
        self.logs.store(1, self.logs.attempt("faults"))
        self.assertNotIn("original", json.dumps(snapshot(e46_workshop)))
        self.logs.store(1, self.logs.stored_fault(51000, 51400, 51321))
        self.logs.contact(2, False)
        self.logs.contact(3)
        self.assertNotIn("original", json.dumps(snapshot(e46_workshop)))

    def unfinished(self, at, mode="check"):
        path = self.logs.store(at, self.logs.attempt(mode))
        record = json.loads(path.read_text())
        for field in ("utc_end", "exit_code"):
            del record[field]
        record.update(
            state="incomplete", port="COM7", warning="PRIVATE", steps=[], provisional_results={}
        )
        path.write_text(json.dumps(record))
        return path, record

    def test_initial_record_keeps_history_and_suppresses_stale_data(self):
        self.mark_reference()
        self.logs.store(2, self.logs.attempt("check"))
        path, _ = self.unfinished(3)
        before = path.read_bytes()
        info = snapshot(e46_workshop)
        rows = info["history"]["periods"][0]["attempts"]
        self.assertEqual(
            rows[0], {"mode": "check", "state": "unfinished", "stamp": "2026-01-01   12:03:00"}
        )
        self.assertIn("volts", rows[1])
        self.assertTrue(rows[2]["original"])
        self.assertEqual(self.current()["check"]["state"], "incomplete")
        self.assertNotIn("power", info["analysis"])
        self.assertNotIn("cooling", info["analysis"])
        self.assertNotIn("COM7", json.dumps(info))
        self.assertEqual(before, path.read_bytes())
        self.logs.store(4, self.logs.attempt("faults"))
        newer = snapshot(e46_workshop)["history"]["periods"][0]["attempts"][0]
        self.assertTrue(newer["order_uncertain"])

    def test_unfinished_record_requires_exact_initial_shape_and_order(self):
        self.logs.contact()
        path, initial = self.unfinished(2)
        for changes in (
            {"steps": [{}]},
            {"exit_code": 1},
            {"error": "PRIVATE"},
            {"provisional_results": {"ident": {}}},
            {"port": "other"},
            {"extra": True},
        ):
            with self.subTest(changes=changes):
                path.write_text(json.dumps(initial | changes))
                self.assertEqual(
                    snapshot(e46_workshop)["history"], {"limited": True, "periods": []}
                )
        path.write_text(json.dumps(initial | {"state": "complete"}))
        with self.assertRaises((KeyError, ValueError)):
            snapshot(e46_workshop)
        path.write_text(json.dumps(initial))
        self.logs.store(1, self.logs.attempt("check") | {"utc_end": initial["utc_start"]})
        self.assertEqual(snapshot(e46_workshop)["history"], {"limited": True, "periods": []})

    def test_report_matches_only_contemporaneous_stored_faults(self):
        from motor_report import associations

        from tests.test_ms43_cli import Cable, Read, reply

        for n, (ignition, injector) in enumerate(
            ((29, 6), (1, 5), (30, 22), (2, 24), (31, 33), (3, 23)), 1
        ):
            with self.subTest(cylinder=n):
                notes = associations([237 + n, ignition, injector])
                self.assertEqual(len(notes), 2)
                self.assertTrue(all(f"Cylinder {n} " in note for note in notes))
        self.assertEqual(associations([238, 1, 5, 18, 103, 202, 228]), [])
        self.assertEqual(len(associations([18, 106, 65, 21, 235, 236, 235])), 3)
        self.logs.contact()
        cable = Cable()
        cable.frames[Read.SHADOW] = reply(bytes([1, 227]) + bytes(9))
        self.logs.store(1, self.logs.attempt("shadow", cable))
        self.logs.store(2, self.logs.attempt("faults"))
        report = snapshot(e46_workshop)["analysis"]
        self.assertEqual(report["faults"], [228])
        self.assertEqual(report["shadow"], [227])
        self.assertEqual(report["links"], [])
        self.logs.store(3, dict(self.logs.attempt("shadow"), state="incomplete", exit_code=1))
        self.assertNotIn("shadow", snapshot(e46_workshop)["analysis"])

    def test_latest_snapshot_and_supply_not_replaced_by_earlier_attempts(self):
        self.logs.contact()
        self.logs.store(1, self.logs.attempt("check"))
        self.assertIn("cooling", snapshot(e46_workshop)["analysis"])
        data = self.logs.attempt("snapshot")
        self.logs.store(2, data)
        report = snapshot(e46_workshop)["analysis"]
        self.assertNotIn("exhaust", report["sample"])
        data["provisional_results"]["engine"]["rpm"] = 753
        self.logs.store(3, data)
        report = snapshot(e46_workshop)["analysis"]
        self.assertIn("exhaust", report["sample"])
        self.assertNotIn("power", report)
        self.logs.store(4, data | {"state": "incomplete", "exit_code": 1})
        self.assertNotIn("sample", snapshot(e46_workshop)["analysis"])
        self.logs.contact(5)
        self.assertEqual(snapshot(e46_workshop)["analysis"], {})
