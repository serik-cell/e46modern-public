import unittest
from unittest.mock import patch

from tests.support import GOOD, IDENT, FakeSerial, load_tool


class FirstContactTests(unittest.TestCase):
    def setUp(self) -> None:
        self.contact = load_tool("e46_first_contact")

    def test_ident_and_checksum(self) -> None:
        self.assertEqual(self.contact.IDENT_FRAME, IDENT)
        self.assertEqual(self.contact.checksum(IDENT[:-1]), 0x16)
        self.assertEqual(self.contact.checksum(b""), 0)
        self.assertIsNone(self.contact.check_ident_constant())
        self.assertTrue(all(self.contact.validate_frame(IDENT).values()))
        self.assertTrue(all(self.contact.validate_frame(GOOD).values()))

    def test_ident_tampering_stops_before_write(self) -> None:
        ser = FakeSerial([])
        with patch.object(self.contact, "IDENT_FRAME", b"\x12\x04\x01\x17"):
            with self.assertRaisesRegex(ValueError, "self-check"):
                self.contact.exchange_ident(ser, self.contact.new_record("COM3"))
        self.assertEqual(ser.writes, [])

    def test_invalid_frames(self) -> None:
        cases = [
            (b"", "length_ok"),
            (b"\x12", "length_ok"),
            (b"\x12\x03\x11", "length_ok"),
            (b"\x12\x05\xa0\xb7", "length_ok"),
            (b"\x12\xff" + bytes(254), "length_ok"),
            (b"\x13\x04\xa0\xb7", "address_ok"),
            (GOOD[:-1] + b"\x00", "checksum_ok"),
        ]
        for frame, failed_check in cases:
            with self.subTest(frame=frame, failed_check=failed_check):
                self.assertFalse(self.contact.validate_frame(frame)[failed_check])

    def test_maximum_frame(self) -> None:
        data = b"\x12\xff\xa0" + bytes(251)
        frame = data + bytes([self.contact.checksum(data)])
        self.assertEqual(len(frame), 255)
        self.assertTrue(all(self.contact.validate_frame(frame).values()))

    def test_status(self) -> None:
        cases = {
            0xA0: "OK",
            0xA1: "busy",
            0xA2: "rejected",
            0xB0: "parameter error",
            0xB1: "function error",
            0xB2: "number error",
            0xFF: "NACK",
            0x01: "unknown",
        }
        for status, meaning in cases.items():
            with self.subTest(status=status):
                self.assertEqual(self.contact.status_meaning(status), meaning)

    def test_formatting(self) -> None:
        self.assertEqual(self.contact.format_hex(IDENT), "12 04 00 16")
        self.assertEqual(self.contact.format_hex(b""), "")
        self.assertEqual(self.contact.format_ascii(b"\x00\x1f A~\x7f\xff"), ".. A~..")

    def test_exchange(self) -> None:
        cases = [
            ([IDENT, GOOD[:2], GOOD[2:]], True, None),
            ([b""], False, "no echo"),
            ([b"WRNG"], False, "wrong echo"),
            ([IDENT[:2]], False, "wrong echo"),
            ([IDENT, b""], False, "timeout on response header"),
            ([IDENT, b"\x12"], False, "timeout on response header"),
            ([IDENT, GOOD[:2], GOOD[2:-1] + b"\x00"], False, "invalid or incomplete"),
            ([IDENT, GOOD[:2], b"\xa0"], False, "invalid or incomplete"),
            ([IDENT, b"\x13\x04"], False, "invalid response address or length"),
            ([IDENT, b"\x12\x03"], False, "invalid response address or length"),
            ([IDENT, b"\x12\x04", b"\xa1\xb7"], False, "ECU did not return OK"),
        ]
        for chunks, ok, error in cases:
            with self.subTest(chunks=chunks):
                ser = FakeSerial(chunks)
                record = self.contact.new_record("COM3")
                self.assertIs(self.contact.exchange_ident(ser, record), ok)
                self.assertEqual(ser.writes, [IDENT])
                self.assertEqual(ser.chunks, [])
                self.assertEqual(record["bytes_sent"], "12 04 00 16")
                self.assertTrue(record["untested_on_vehicle"])
                if error:
                    self.assertIn(error, record["error"])
                else:
                    self.assertEqual(record["response"], "12 08 A0 54 45 53 54 AC")
                    self.assertEqual(record["status_meaning"], "OK")
                    self.assertTrue(all(record["validation"].values()))
                    self.assertEqual(ser.reads, [(4, 0.5), (2, 2.0), (6, 0.5)])

    def test_partial_write_never_retries(self) -> None:
        ser = FakeSerial([], written=2)
        record = self.contact.new_record("COM3")
        self.assertFalse(self.contact.exchange_ident(ser, record))
        self.assertEqual(ser.writes, [IDENT])
        self.assertEqual(ser.reads, [])
        self.assertEqual(record["bytes_sent"], "12 04")
        self.assertEqual(record["bytes_written"], 2)

    def test_read_exception_preserves_send_record(self) -> None:
        ser = FakeSerial([])
        record = self.contact.new_record("COM3")
        with patch.object(ser, "read", side_effect=OSError("synthetic disconnect")):
            with self.assertRaisesRegex(OSError, "synthetic disconnect"):
                self.contact.exchange_ident(ser, record)
        self.assertEqual(ser.writes, [IDENT])
        self.assertEqual(record["bytes_sent"], "12 04 00 16")
