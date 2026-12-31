# -----------------------------------------------------------------------------
# Blighter Restrictor - tests for the parent app's PC tab (since 1.4.9).
#
# Purpose: selecting another child while a PC is still being read must not stop
# the tab: the new child's PC is read at once, late answers about the child
# before are left out, and the buttons come back.
# Run:  QT_QPA_PLATFORM=offscreen python3 tests/test_pc_tab.py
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
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "parent"))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
from blighter_parent import pc_tab  # noqa: E402
from blighter_parent.config_store import Child  # noqa: E402

HUGO, ELLA = Child("Hugo", "192.168.1.5", "hugo"), Child("Ella", "192.168.1.6", "ella")


class PCTab(unittest.TestCase):
    def setUp(self):
        self.jobs = []                    # (job, ok, err), answered one at a time below
        p = mock.patch.object(pc_tab, "run_bg", lambda job, ok=None, err=None, quiet=False: self.jobs.append((job, ok, err)))
        p.start()
        self.addCleanup(p.stop)
        self.t = pc_tab.PCTab(SimpleNamespace(get=lambda c: SimpleNamespace(
            get=lambda: {"mode": c.name, "allow": [], "block": []},
            status=lambda: {"child_user": c.child_user, "helper_version": c.name}, reload=lambda: {"message": "ok"})))

    def answer(self, i=0, fail=False):
        job, ok, err = self.jobs.pop(i)
        err("off") if fail else ok(job())

    def select(self, child):
        self.t.set_child(child)
        self.t.refresh()

    def check_shown(self, child):
        self.assertEqual((self.t.fields["mode"].text(), self.t.fields["helper_version"].text()), (child.name, child.name))
        self.assertTrue(self.t.btn_refresh.isEnabled() and self.t.btn_reload.isEnabled())
        self.assertFalse(self.t.busy or self.jobs)

    def test_another_child_at_each_step(self):
        for steps in (0, 1):
            for fail in (False, True):
                self.select(HUGO)
                for _ in range(steps):
                    self.answer()
                self.select(ELLA)                      # Hugo's answer comes after this
                self.answer(fail=fail)
                self.answer()
                self.answer()
                self.check_shown(ELLA)

    def test_and_back_again(self):
        self.select(HUGO)
        self.select(ELLA)
        self.select(HUGO)
        while self.jobs:
            self.answer(-1)
        self.check_shown(HUGO)

    def test_during_reload(self):
        self.select(HUGO)
        self.answer()
        self.answer()
        self.t.reload_squid()
        self.select(ELLA)
        while self.jobs:
            self.answer()
        self.check_shown(ELLA)

    def test_reload_and_refresh(self):
        self.select(HUGO)
        self.answer()
        self.answer()
        self.t.reload_squid()
        self.assertFalse(self.t.btn_reload.isEnabled())
        while self.jobs:
            self.answer()
        self.check_shown(HUGO)


if __name__ == "__main__":
    unittest.main()
