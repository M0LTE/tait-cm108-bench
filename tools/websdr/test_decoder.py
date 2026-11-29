#!/usr/bin/env python3
"""Unit test for the WebSDR audio decoder.

The capture in testdata/capture.bin was taken from the live Wessex WebSDR on
2026-11-29. It is 12 websocket binary messages, each stored as a 4-byte
big-endian length followed by the payload. The expected output in
testdata/expected.raw was produced by running the same messages through the
served websdr-sound.js decoder in Node, so this test checks the Python port
against the original browser code, not against itself.

Run with: python3 -m unittest test_decoder
"""

import array
import os
import struct
import unittest

from wsdr import Decoder

HERE = os.path.dirname(os.path.abspath(__file__))
CAPTURE = os.path.join(HERE, "testdata", "capture.bin")
EXPECTED = os.path.join(HERE, "testdata", "expected.raw")


def read_capture(path):
    messages = []
    with open(path, "rb") as f:
        while True:
            head = f.read(4)
            if not head:
                break
            n = struct.unpack(">I", head)[0]
            messages.append(f.read(n))
    return messages


class DecoderTest(unittest.TestCase):
    def test_matches_browser_decoder(self):
        messages = read_capture(CAPTURE)
        self.assertEqual(len(messages), 12)

        dec = Decoder()
        out = array.array("h")
        for msg in messages:
            out.extend(dec.feed(msg))

        self.assertEqual(dec.sample_rate, 8000)
        self.assertEqual(len(out), 4608)

        with open(EXPECTED, "rb") as f:
            expected = array.array("h")
            expected.frombytes(f.read())
        self.assertEqual(len(expected), len(out))
        self.assertEqual(list(out), list(expected))

        # The last S-meter value in the capture is 416 (41.6 dB, the raw
        # value is tenths of a dB above the receiver's -127 dB floor).
        self.assertEqual(dec.smeter_raw, 416)

    def test_first_message_carries_setup(self):
        messages = read_capture(CAPTURE)
        dec = Decoder()
        # The first message carries the setup commands (0x81 sample rate,
        # 0x82 filter scale, 0x83 filter flags) and the first audio block.
        out = dec.feed(messages[0])
        self.assertEqual(dec.sample_rate, 8000)
        self.assertEqual(len(out), 384)
        commands = [cmd for _, cmd in dec.last_commands]
        self.assertIn(0x81, commands)
        self.assertIn(0x82, commands)
        self.assertIn(0x83, commands)


if __name__ == "__main__":
    unittest.main()
