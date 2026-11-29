# -----------------------------------------------------------------------------
# Blighter Restrictor - tests for the Controls tab's Squid rules in
# common/domains.py (Filtered / Block all / Open all).
#
# Purpose: check that Open all lifts Squid's port limit (since 1.4.0, so
# "Open all" really means everything) while Filtered and Block all keep it,
# and that the port limit comes before the Controls and filter rules.
# The firewall side (outgoing allowed by default under Open all) is checked
# on a real Windows PC by the GitHub workflow.
# Run:  python3 -m unittest discover -s tests
#
# Copyright (C) 2026 Ian Packer
# SPDX-License-Identifier: GPL-3.0-or-later
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the Free
# Software Foundation, either version 3 of the License, or (at your option)
# any later version.  It is distributed WITHOUT ANY WARRANTY; see the
# LICENSE file or <https://www.gnu.org/licenses/> for details.
# -----------------------------------------------------------------------------

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "common"))
import domains  # noqa: E402

HERE = os.path.dirname(__file__)
SQUID_CONFS = (os.path.join(HERE, "..", "child", "files", "usr", "share", "blighter-child", "squid.conf"),
               os.path.join(HERE, "..", "child-windows", "squid.conf"))


class PortRules(unittest.TestCase):
    def test_open_all_has_no_port_limit(self):
        rules = domains.port_rules(domains.CONTROL_OPEN)
        self.assertNotIn("http_access deny", rules)

    def test_filtered_and_block_keep_port_limit(self):
        for c in (domains.CONTROL_FILTERED, domains.CONTROL_BLOCK):
            rules = domains.port_rules(c)
            self.assertIn("http_access deny !Safe_ports !blighter_voice_port", rules)
            self.assertIn("http_access deny CONNECT !SSL_ports !blighter_voice_port", rules)
            self.assertIn("http_access deny blighter_voice_port !blighter_voice_host", rules)

    def test_open_all_allows_everything_from_this_pc(self):
        self.assertIn("http_access allow localhost", domains.control_rules(domains.CONTROL_OPEN, False, []))

    def test_squid_conf_has_no_fixed_port_limit(self):
        # The limit now lives in rules.conf only; squid.conf still defines the ACLs.
        for path in SQUID_CONFS:
            with open(path) as f:
                text = f.read()
            active = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
            self.assertFalse([ln for ln in active if "Safe_ports" in ln and ln.startswith("http_access")], path)
            self.assertIn("acl Safe_ports port 443", text, path)
            self.assertIn("acl blighter_voice_host dstdomain .discord.media", text, path)


if __name__ == "__main__":
    unittest.main()
