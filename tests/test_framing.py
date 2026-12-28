"""Regression tests for the RFLink receive path."""

from unittest import TestCase
from unittest.mock import Mock, patch

from rflink.protocol import EventHandling

UP = b"20;01;RTS;ID=147907;SWITCH=01;CMD=UP;\r\n"
DOWN = b"20;02;RTS;ID=147907;SWITCH=01;CMD=DOWN;\r\n"
ACK = b"20;03;OK;\r\n"


class TestReceiveFrames(TestCase):
    """Check that errors are isolated to the affected line."""

    def setUp(self):
        """Collect events in the order they reach the application."""
        self.events = []
        self.protocol = EventHandling(loop=Mock(), event_callback=self.events.append)
        self.protocol.handle_response_packet = Mock()

    def test_bad_bytes_between_packets(self):
        """Keep both neighbours and the acknowledgement in a single read."""
        with self.assertLogs("rflink.protocol", level="WARNING") as logs:
            self.protocol.data_received(UP + b"bad\xff\r\n" + DOWN + ACK)

        self.assertEqual([e["command"] for e in self.events], ["up", "down"])
        self.protocol.handle_response_packet.assert_called_once_with(
            {"node": "gateway", "protocol": "unknown", "ok": True}
        )
        self.assertEqual(len(logs.records), 1)
        record = logs.records[0]
        self.assertIs(record.exc_info[0], UnicodeDecodeError)
        self.assertIsNotNone(record.exc_info[2])
        self.assertIn(repr(b"bad\xff"), record.getMessage())

    def test_bad_packet_across_reads(self):
        """Discard the whole bad line, including an already buffered prefix."""
        self.protocol.data_received(UP[:-2])
        with self.assertLogs("rflink.protocol", level="WARNING") as logs:
            self.protocol.data_received(b"\xff" + b"x" * 1000 + b"\r")
            self.protocol.data_received(b"\n" + DOWN)

        self.assertEqual([e["command"] for e in self.events], ["down"])
        self.assertLess(len(logs.records[0].getMessage()), 256)

    def test_bad_line_in_separate_read(self):
        """Resume normally after undecodable bytes or a malformed header."""
        with self.assertLogs("rflink.protocol", level="WARNING"):
            self.protocol.data_received(b"\xff\r\n")
            self.protocol.data_received(UP + b"not a packet\r\n" + DOWN)

        self.assertEqual([e["command"] for e in self.events], ["up", "down"])

    def test_bad_sensor_field(self):
        """Keep valid measurements in a partially readable packet."""
        with self.assertLogs("rflink.parser", level="WARNING"):
            self.protocol.data_received(b"20;06;Alecto;ID=abcd;TEMP=ZZZZ;HUM=45;\r\n")

        values = {e["sensor"]: e["value"] for e in self.events}
        self.assertNotIn("temperature", values)
        self.assertEqual(values["humidity"], 45)

    def test_split_utf8(self):
        """Allow a read boundary inside a multibyte character."""
        self.protocol.data_received(b"20;04;M\xc3")
        self.protocol.data_received(b"\xbcller;ID=1;CMD=ON;\r\n")

        self.assertEqual([e["command"] for e in self.events], ["on"])

    def test_parse_error(self):
        """Log a missing Kaku ID and continue with the next packet."""
        packet = b"20;05;Kaku;SWITCH=1;CMD=ON;"
        with self.assertLogs("rflink.protocol", level="ERROR") as logs:
            self.protocol.data_received(packet + b"\r\n" + UP)

        self.assertEqual([e["command"] for e in self.events], ["up"])
        self.assertIn(repr(packet), logs.records[0].getMessage())
        self.assertIs(logs.records[0].exc_info[0], KeyError)
        self.assertIsNotNone(logs.records[0].exc_info[2])

    def test_unexpected_error(self):
        """Do not treat unexpected decoder failures as malformed input."""
        with patch("rflink.protocol.decode_packet", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.protocol.data_received(UP)

    def test_callback_error(self):
        """Do not catch application errors in the packet parser."""
        self.protocol.event_callback = Mock(side_effect=ValueError)
        with self.assertRaises(ValueError):
            self.protocol.data_received(UP)
