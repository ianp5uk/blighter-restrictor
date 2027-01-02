# -----------------------------------------------------------------------------
# Blighter Restrictor - tests for the extra time box, for the limit on waiting
# for a PC, and for checks that failed on the PC (since 1.4.10).
#
# Purpose: the box shows the extra time set on the selected child's PC until it
# has passed or was ended, never another child's; a time being typed is kept;
# no command waits for ever for a PC that goes away at a bad moment; and the PC
# tab says "Not known", not "No", when the PC could not tell.
# Run:  QT_QPA_PLATFORM=offscreen python3 tests/test_extra_time.py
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
import socket
import sys
import threading
import time
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "parent"))

import paramiko  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
from blighter_parent import controls_tab, pc_tab, remote  # noqa: E402
from blighter_parent.config_store import Child  # noqa: E402
from blighter_parent.shared import lockout  # noqa: E402

HUGO, ELLA = Child("Hugo", "192.168.1.5", "hugo"), Child("Ella", "192.168.1.6", "ella")
NOON = datetime(2027, 1, 2, 12, 0)


class PC:
    def __init__(self):
        self.extension = ""

    def login(self):
        return {"schedule": dict(lockout.empty_schedule(), enabled=True), "limited": True, "enforced": True,
                "allowed": True, "next_lock": "21:00", "extension": self.extension}

    def get(self):
        return {"control": {"state": "filtered"}, "login": self.login()}

    def extend(self, until):
        self.extension = until
        return {"ok": True, "message": "", "login": self.login()}


class ExtraTime(unittest.TestCase):
    def setUp(self):
        self.jobs, self.pcs, self.now = [], {HUGO.id: PC(), ELLA.id: PC()}, NOON
        clock = mock.Mock(wraps=datetime)
        clock.now.side_effect = lambda *_: self.now
        for target, name, new in ((controls_tab, "datetime", clock),
                                  (controls_tab, "run_bg", lambda job, ok=None, err=None, quiet=False: self.jobs.append((job, ok, err))),
                                  (controls_tab.ControlsTab, "_show_clock", lambda *_: None),
                                  (controls_tab.QMessageBox, "critical", lambda *a: self.told.append(a[-1]))):
            p = mock.patch.object(target, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.told = []
        self.t = controls_tab.ControlsTab(SimpleNamespace(get=lambda c: self.pcs[c.id]))

    def answer(self, error=""):
        job, ok, err = self.jobs.pop(0)
        err(error) if error else ok(job())

    def select(self, child):
        self.t.set_child(child)
        self.t.refresh()
        self.answer()

    def box(self):
        return self.t.extra_time.text()

    def type(self, text):
        self.t.extra_time.selectAll()
        QTest.keyClicks(self.t.extra_time, text)

    def test_each_child_has_its_own(self):
        self.select(HUGO)
        self.type("23:30")
        self.t.b_extra.click()
        self.assertFalse(self.t.extra_time.isEnabled())           # only while it is being set
        self.answer()
        self.assertEqual((self.pcs[HUGO.id].extension, self.pcs[ELLA.id].extension), ("23:30", ""))
        self.assertEqual(self.box(), "23:30")
        self.select(ELLA)
        self.assertEqual(self.box(), "22:00")
        self.select(HUGO)
        self.assertEqual(self.box(), "23:30")
        self.t.b_extra_end.click()
        self.answer()
        self.assertEqual(self.box(), "22:00")

    def test_read_after_a_restart(self):
        self.pcs[ELLA.id].extension = "22:45"
        self.select(ELLA)
        self.assertEqual(self.box(), "22:45")

    def test_typing_during_and_after_reading(self):
        self.pcs[HUGO.id].extension = "22:45"
        self.select(HUGO)
        self.t.refresh()
        self.assertTrue(self.t.extra_time.isEnabled())
        self.type("23:1")
        self.answer()
        self.assertEqual(self.box(), "23:1")
        self.select(ELLA)
        self.select(HUGO)
        self.assertEqual(self.box(), "22:45")

    def test_it_passes(self):
        self.pcs[HUGO.id].extension = "12:30"
        self.select(HUGO)
        self.assertAlmostEqual(self.t._extra_timer.interval(), 1805000, delta=10)
        self.now += timedelta(minutes=31)
        self.pcs[HUGO.id].extension = ""
        self.t._extra_over()
        self.assertEqual(self.box(), "22:00")
        self.answer()
        self.assertEqual(self.box(), "22:00")
        self.assertFalse(self.t._extra_timer.isActive())

    def test_no_answer(self):
        self.select(HUGO)
        self.type("23:30")
        self.t.b_extra.click()
        self.answer(f"Hugo's PC {remote.NO_ANSWER} 120 seconds.")
        self.assertIn("may or may not", self.told[0])
        self.assertEqual(self.box(), "23:30")
        self.assertTrue(self.t.extra_time.isEnabled())
        self.answer()                                             # the PC is read again by itself
        self.assertTrue(self.t.b_extra.isEnabled())

    def test_switching_child_while_it_is_set(self):
        self.select(HUGO)
        self.type("23:30")
        self.t.b_extra.click()
        late = self.jobs.pop()
        self.select(ELLA)
        late[1](late[0]())
        self.assertEqual((self.box(), self.t.extra_time.isEnabled(), self.pcs[ELLA.id].extension), ("22:00", True, ""))


class NotKnown(unittest.TestCase):
    def test_pc_tab(self):
        status = {"child_user": "hugo", "squid_running": False, "firewall_active": False, "proxy_locked": True,
                  "child_is_admin": None, "unknown": {"squid_running": "sc.exe gave error 5: <Access> denied"}}
        with mock.patch.object(pc_tab, "run_bg", lambda job, ok=None, err=None, quiet=False: ok(job())):
            t = pc_tab.PCTab(SimpleNamespace(get=lambda c: SimpleNamespace(get=lambda: {}, status=lambda: status)))
            t.set_child(HUGO)
            t.refresh()
            text = {k: f.text() for k, f in t.fields.items()}
            self.assertIn("Not known", text["squid_running"])
            self.assertIn("error 5: &lt;Access&gt; denied", text["squid_running"])
            self.assertIn("No - child can bypass", text["firewall_active"])
            del status["unknown"]                                 # an older child part
            t.refresh()
            self.assertIn("<b>No</b>", t.fields["squid_running"].text())


class Silent(paramiko.ServerInterface):
    """A PC that stops answering: at "start" of the command, or at its "end"."""
    def __init__(self, when):
        self.when, self.hold = when, threading.Event()

    def check_auth_password(self, *_):
        return paramiko.AUTH_SUCCESSFUL

    def check_channel_request(self, *_):
        return paramiko.OPEN_SUCCEEDED

    def check_channel_exec_request(self, channel, _command):
        if self.when == "start":
            self.hold.wait(20)
        else:
            threading.Timer(0.2, lambda: (channel.send(b"{}"), channel.shutdown_write())).start()
        return True


class Limit(unittest.TestCase):
    def test_every_wait_ends(self):
        key = paramiko.RSAKey.generate(2048)
        for when in ("start", "end"):
            with self.subTest(when):
                listener = socket.create_server(("127.0.0.1", 0))
                server = Silent(when)

                def serve():
                    t = paramiko.Transport(listener.accept()[0])
                    t.add_server_key(key)
                    t.start_server(server=server)
                    self.transport = t
                threading.Thread(target=serve, daemon=True).start()
                child = Child("Hugo", "127.0.0.1", "hugo")
                child.port = listener.getsockname()[1]
                r = remote.Remote(child, "x", "")
                began = time.monotonic()
                with self.assertRaisesRegex(remote.RemoteError, remote.NO_ANSWER):
                    r.run_helper(["get"], timeout=2)
                self.assertLess(time.monotonic() - began, 6)
                server.hold.set()
                self.transport.close()
                listener.close()


if __name__ == "__main__":
    unittest.main()
