# -----------------------------------------------------------------------------
# Blighter Restrictor - tests for the Controls tab's Squid rules in
# common/domains.py (Filtered / Block all / Open all).
#
# Purpose: check that Squid has no port limit in any state (since 1.4.0 the
# filters work on the domain whatever the port) and the Controls rules.
# The firewall side (Open all, and the filter mode's direct ports under
# Filtered) is checked on a real Windows PC by the GitHub workflow.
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


class NoPortLimit(unittest.TestCase):
    def test_squid_conf_has_no_port_limit(self):
        # Since 1.4.0 the filters work on the domain whatever the port.
        for path in SQUID_CONFS:
            with open(path) as f:
                active = [ln for ln in f.read().splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
            for word in ("Safe_ports", "SSL_ports", "blighter_voice_port"):
                self.assertFalse([ln for ln in active if word in ln], (path, word))
            self.assertIn("include /etc/squid/blighter/rules.conf", active, path)

    def test_control_rules_mention_no_ports(self):
        for c in domains.CONTROLS:
            self.assertNotIn("port", domains.control_rules(c, True, ["192.168.1.0/24"]).replace("# ", ""))

    def test_open_all_allows_everything_from_this_pc(self):
        self.assertIn("http_access allow localhost", domains.control_rules(domains.CONTROL_OPEN, False, []))

    def test_discord_switch_covers_voice_servers(self):
        # With no voice-port ACL, .discord.media is covered by the switch itself.
        self.assertIn(".discord.media", domains.discord_rules(False))
        self.assertIn("http_access deny blighter_discord", domains.discord_rules(False))


if __name__ == "__main__":
    unittest.main()
