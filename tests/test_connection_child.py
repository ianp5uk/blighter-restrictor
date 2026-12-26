# -----------------------------------------------------------------------------
# Blighter Restrictor - tests for the child helpers' connection points.
#
# Purpose: check that the Windows and Ubuntu helpers are unchanged when their
# connection points are empty (as shipped), and that a program importing it
# can add commands, features and setup / minute / removal steps.
# Runs on any system: nothing on the PC is touched.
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

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "common"))


WINDOWS = os.path.join(HERE, "..", "child-windows", "blighter-apply.py")
UBUNTU = os.path.join(HERE, "..", "child", "files", "usr", "sbin", "blighter-apply")


def load(path=WINDOWS):
    root = tempfile.mkdtemp()
    with mock.patch.dict(os.environ, {"BLIGHTER_SQUID_ROOT": root}):
        spec = importlib.util.spec_from_loader("helper", importlib.machinery.SourceFileLoader("helper", path))
        m = importlib.util.module_from_spec(spec)
        with mock.patch.object(sys, "dont_write_bytecode", True):
            spec.loader.exec_module(m)
    m.CHILD_CONF = os.path.join(root, "child.conf")
    m.LOGIN_DIR = root
    m.is_elevated = lambda: True
    if path == UBUNTU:
        m.CONTROL_FILE = m.LEGACY_PAUSED = os.path.join(root, "none")
        m.BASE = os.path.join(root, "squid")
        for name in ("MODE_FILE", "ALLOW_FILE", "BLOCK_FILE", "RULES_FILE", "ERR_DIR"):
            setattr(m, name, os.path.join(m.BASE, os.path.basename(getattr(m, name))))
    return m


def call(m, *args):
    """(exit code or message, what was printed)"""
    buf = io.StringIO()
    code = 0
    with mock.patch.object(sys, "argv", ["helper", *args]), \
            mock.patch.object(os, "geteuid", lambda: 0, create=True), contextlib.redirect_stdout(buf):
        try:
            m.main()
        except SystemExit as e:
            code = e.code
    return code, buf.getvalue()


class Shipped(unittest.TestCase):
    load = staticmethod(load)

    def test_nothing_connected(self):
        m = self.load()
        self.assertEqual((m.FEATURES, m.EXTRA_COMMANDS, m.INIT_HOOKS, m.TICK_HOOKS, m.RELEASE_HOOKS),
                         ([], {}, [], [], []))

    def test_unknown_command_still_refused(self):
        code, _ = call(self.load(), "pages", "on")
        self.assertIn("usage", str(code))

    def test_init_writes_rules(self):
        m = self.load()
        code, text = call(m, "init")
        self.assertIn("ready", text)
        self.assertTrue(os.path.exists(m.RULES_FILE))


class Connected(unittest.TestCase):
    load = staticmethod(load)

    def test_command_and_features(self):
        m = self.load()
        m.EXTRA_COMMANDS["pages"] = lambda rest: m.out({"ok": True, "args": rest})
        code, text = call(m, "pages", "on")
        self.assertEqual((code, json.loads(text)), (0, {"ok": True, "args": ["on"]}))
        m.FEATURES.append("pages")
        with mock.patch.object(m, "engine") as eng, mock.patch.object(m, "opera_blocked", return_value=True):
            eng.return_value.describe.return_value = {}
            _, text = call(m, "get")
        self.assertEqual(json.loads(text)["features"], ["pages"])

    def test_own_commands_cannot_be_replaced(self):
        m = self.load()
        m.EXTRA_COMMANDS["init"] = lambda rest: self.fail("the built-in command must win")
        call(m, "init")

    def test_init_failure_stops_setup(self):
        m = self.load()

        def broken():
            raise RuntimeError("no certificate")
        m.INIT_HOOKS.append(broken)
        code, _ = call(m, "init")
        self.assertIn("no certificate", str(code))

    def test_tick_runs_after_login_times_even_if_they_fail(self):
        m = self.load()
        open(m.CHILD_CONF, "w").close()
        order = []
        m.TICK_HOOKS[:] = [lambda: 1 / 0, lambda: order.append("hook")]
        with mock.patch.object(m, "engine") as eng, contextlib.redirect_stderr(io.StringIO()):
            eng.return_value.tick.side_effect = lambda: order.append("login")
            call(m, "tick")
        self.assertEqual(order, ["login", "hook"])
        order.clear()
        with mock.patch.object(m, "engine") as eng, contextlib.redirect_stderr(io.StringIO()):
            eng.return_value.tick.side_effect = OSError("x")
            with self.assertRaises(OSError):
                call(m, "tick")
        self.assertEqual(order, ["hook"])

    def test_release_reports_failure(self):
        m = self.load()
        m.RELEASE_HOOKS.append(lambda: 1 / 0)
        with mock.patch.object(m, "engine") as eng:
            eng.return_value.release.return_value = (True, "Unlocked.")
            code, text = call(m, "release")
        self.assertEqual(code, 1)
        self.assertIn("Unlocked.", json.loads(text)["message"])


class ShippedUbuntu(Shipped):
    load = staticmethod(lambda: load(UBUNTU))


class ConnectedUbuntu(Connected):
    load = staticmethod(lambda: load(UBUNTU))


if __name__ == "__main__":
    unittest.main()
