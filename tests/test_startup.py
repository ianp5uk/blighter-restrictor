# -----------------------------------------------------------------------------
# Blighter Restrictor - test of starting up (parent/blighter_parent/startup.py).
#
# Purpose: a locked keyring must not keep the window off the screen, the app
# must carry on by itself once it is unlocked, and a second copy must bring the
# first one forward instead of starting.  Uses a pretend keyring and a temporary
# settings folder; nothing on this computer is read or changed.
# Run: QT_QPA_PLATFORM=offscreen python3 tests/test_startup.py
#
# Copyright (C) 2026 Ian Packer
# SPDX-License-Identifier: GPL-3.0-or-later
# -----------------------------------------------------------------------------

import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

TMP = tempfile.mkdtemp()
os.environ.update(XDG_CONFIG_HOME=TMP, APPDATA=TMP, XDG_RUNTIME_DIR=TMP, QT_QPA_PLATFORM="offscreen")
PARENT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "parent")
sys.path.insert(0, PARENT)

from PySide6.QtWidgets import QApplication  # noqa: E402

import blighter_parent.app as app_mod  # noqa: E402
from blighter_parent import config_store, startup  # noqa: E402

app = QApplication([])
KEEP = []


class Keyring:
    """Waits while locked, as the real one does; `lost`: never answers that request."""

    def __init__(self, locked, lost=False):
        self.locked, self.lost, self.opened, self.reads = locked, lost, threading.Event(), 0

    def unlock(self):
        self.locked = False
        self.opened.set()

    def get_password(self, service, cid):
        self.reads += 1
        if self.locked:
            self.opened.wait()
            if self.lost:
                threading.Event().wait()
        return "secret-" + cid


def until(what, seconds=8):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)
    return what()


def window(ring):
    class Store(config_store.Store):
        def __init__(self):
            super().__init__()
            self._keyring = ring
            self.children = [config_store.Child("Tom", "192.0.2.1", "tom", id="a")]
    started = []
    for p in (mock.patch.object(app_mod, "Store", Store), mock.patch.object(app_mod, "run_bg", lambda *a, **k: None),
              mock.patch.object(app_mod, "ask_password", lambda *a: started.append("asked")),
              mock.patch.object(app_mod.Collector, "start", lambda self, c: started.append(c.id)),
              mock.patch.object(startup, "store_locked", lambda: ring.locked)):
        p.start()
    w = app_mod.MainWindow()
    w.show()
    KEEP.append(w)
    return w, started


class Startup(unittest.TestCase):
    def tearDown(self):
        mock.patch.stopall()

    def test_unlocked(self):
        ring = Keyring(False)
        w, started = window(ring)
        self.assertFalse(w.waiting.isVisible())
        self.assertIn("a", started)
        ring.locked = True                       # locks itself later: not asked again
        self.assertEqual(w.store.get_password(w.store.children[0]), "secret-a")
        self.assertEqual(ring.reads, 1)

    def test_locked_then_unlocked(self):
        for lost in (False, True):
            ring = Keyring(True, lost)
            w, started = window(ring)
            self.assertTrue(w.waiting.isVisible())
            self.assertEqual((started, w.list.count()), ([], 0))
            ring.unlock()
            self.assertTrue(until(lambda: not w.waiting.isVisible()))
            self.assertIn("a", started)
            self.assertEqual(w.list.count(), 1)

    def test_carry_on_without(self):
        ring = Keyring(True)
        w, started = window(ring)
        w.waiting.without.emit()
        self.assertFalse(w.waiting.isVisible())
        self.assertEqual(started[0], "asked")
        self.assertTrue(w.centralWidget().isEnabled())

    def test_one_copy(self):
        run = [sys.executable, "-u", "-c", "import blighter_parent.app as a; a.MainWindow._welcome = lambda s: None; "
               "a.MainWindow.come_forward = lambda s, t='': print('forward', t, flush=True); a.main()"]
        env = dict(os.environ, PYTHONPATH=PARENT, XDG_ACTIVATION_TOKEN="tok")
        first = subprocess.Popen(run, env=env, stdout=subprocess.PIPE, text=True)
        self.assertIn("shield", first.stdout.readline())
        second = subprocess.run(run, env=env, capture_output=True, text=True, timeout=20)
        self.assertIn("already running", second.stdout)
        self.assertEqual(first.stdout.readline().strip(), "forward tok")
        first.kill()                             # cut off: leaves its socket behind
        first.wait()
        third = subprocess.Popen(run, env=env, stdout=subprocess.PIPE, text=True)
        self.assertIn("shield", third.stdout.readline())
        third.kill()


if __name__ == "__main__":
    ok = unittest.main(exit=False).result.wasSuccessful()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if ok else 1)
