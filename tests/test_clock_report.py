# -----------------------------------------------------------------------------
# Blighter Restrictor - tests for the parent app's clock notice (since 1.4.8).
#
# Purpose: check clock_report() in parent/blighter_parent/controls_tab.py -
# the orange notice and child-list words built from a child PC's clock, time
# zone and its own measurement against the internet time server: that a
# wrong PARENT clock is spotted and warned about while a ticked child is
# still set to it, and that large errors read in hours, not minutes.
# Needs PySide6 (run in the Ubuntu 26.04 CI job with Ubuntu's own PySide6).
#
# Copyright (C) 2026 Ian Packer
# SPDX-License-Identifier: GPL-3.0-or-later
# -----------------------------------------------------------------------------

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "parent"))
from blighter_parent.controls_tab import clock_report  # noqa: E402

ZONE = ("Europe/London", "GMT Standard Time", 0.0)
NOW = 1_797_616_720.0


def login(child_ahead, server=None, align=False, auto=True, last=None):
    """A child's reply: its clock child_ahead seconds ahead of this PC's,
    server = its clock minus the time server's (None = not measured)."""
    t = {"tz": "Europe/London", "offset": 0.0, "auto": auto, "align": align, "last": last,
         "server": None if server is None else {"off": server, "error": "", "age": 60.0}}
    return {"clock": NOW + child_ahead, "time": t}


def report(lg):
    return clock_report(lg, NOW - 0.1, NOW + 0.1, "Barney-Games", "linux", zone=ZONE, my_auto=True)


class ClockReport(unittest.TestCase):
    def test_all_right(self):
        self.assertEqual(report(login(5, server=3))["text"], "")

    def test_parent_clock_wrong_warned_but_still_aligned(self):
        # Child right by the server, this PC a day behind: the child looks a day ahead.
        r = report(login(86400, server=2, align=True))
        self.assertIn("This PC's clock appears to be about 24 hours behind internet time", r["text"])
        self.assertIn("kept aligned with this PC, so its clock is out too", r["text"])
        self.assertIn("this PC's clock?", r["problem"])
        self.assertTrue(r["fix"])                             # still set to this PC, as asked

    def test_child_wrong_parent_right(self):
        r = report(login(72000, server=72000))
        self.assertNotIn("This PC's clock", r["text"])
        self.assertIn("about 20 hours ahead of this PC's", r["text"])
        self.assertEqual(r["problem"], "clock")
        self.assertFalse(r["fix"])                            # not ticked: only reported

    def test_aligned_child_with_wrong_parent_no_false_fix_failure(self):
        last = {"ok": False, "message": "the time server says this PC's clock is about 24 hours behind"}
        r = report(login(0, server=-86400, align=True, last=last))
        self.assertIn("This PC's clock appears to be about 24 hours behind", r["text"])
        self.assertNotIn("Could not keep the clock aligned", r["text"])

    def test_own_automatic_time_off_mentioned(self):
        r = clock_report(login(86400, server=2), NOW - 0.1, NOW + 0.1, "B", "linux", zone=ZONE, my_auto=False)
        self.assertIn("This PC's own automatic time setting is <b>off</b>", r["text"])


if __name__ == "__main__":
    unittest.main()
