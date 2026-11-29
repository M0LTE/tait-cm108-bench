#!/usr/bin/env python3
"""Tests for the FM filter default and the tune query.

The page clamps the FM passband to +/-15 kHz. A narrower request loses part
of the sweep deviation, so the recorder must always ask for at least the
widest the page allows.
"""

import unittest

from wsdr import MODE_FILTER, band_for_freq, tune_query
import websdr_rec


class FmFilterTest(unittest.TestCase):
    def test_default_is_widest(self):
        self.assertEqual(MODE_FILTER["fm"], (-15.0, 15.0))

    def test_query_has_widest_filter_and_fm_mode(self):
        q = tune_query(50660.0, band_for_freq(50660.0), -15.0, 15.0,
                       "FM", "websdr-rec")
        self.assertIn("lo=-15.00", q)
        self.assertIn("hi=15.00", q)
        self.assertIn("mode=4", q)

    def test_narrow_request_is_widened(self):
        args = websdr_rec.parse_args(
            ["--mode", "FM", "--lo", "-3", "--hi", "3"])
        self.assertEqual(args.lo, -15.0)
        self.assertEqual(args.hi, 15.0)

    def test_wider_request_is_kept(self):
        args = websdr_rec.parse_args(
            ["--mode", "FM", "--lo", "-20", "--hi", "20"])
        self.assertEqual(args.lo, -20.0)
        self.assertEqual(args.hi, 20.0)


if __name__ == "__main__":
    unittest.main()