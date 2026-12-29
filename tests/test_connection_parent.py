# -----------------------------------------------------------------------------
# Blighter Restrictor - tests for the parent app's connection points.
#
# Purpose: check that the Activity tab, collector and main window behave as
# before when nothing is connected, and that a program built on this one can
# subclass them, use its own settings folder and add to the Activity tab.
# Needs PySide6; no window appears (offscreen) and no PC is contacted.
# Run:  QT_QPA_PLATFORM=offscreen python3 tests/test_connection_parent.py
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
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = tempfile.mkdtemp()
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "parent"))

import blighter_parent  # noqa: E402
from PySide6.QtCore import QObject, Qt, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication, QCheckBox  # noqa: E402

app = QApplication.instance() or QApplication([])
from blighter_parent import accesslog, collector, config_store  # noqa: E402
from blighter_parent import app as app_mod  # noqa: E402
from blighter_parent.activity_tab import ActivityTab  # noqa: E402

CHILD = SimpleNamespace(id="c1", name="Test")
LINE = "%.3f 45 127.0.0.1 TCP_TUNNEL/200 3456 CONNECT www.bbc.co.uk:443 - HIER_DIRECT/1.2.3.4 -"


class FakeCollector(QObject):
    updated = Signal(str)

    def __init__(self):
        super().__init__()
        self.a = collector.ChildActivity()
        self.a.merge([accesslog.parse_line(LINE % time.time())])

    def activity(self, _cid):
        return self.a

    def is_active(self, _cid):
        return True


class Pages(ActivityTab):
    def __init__(self, c):
        super().__init__(c)
        self.opened = []
        self.top.addWidget(QCheckBox("Show pages"))

    def site_text(self, e):
        return e.host + " - news"

    def site_tip(self, e):
        return "words"

    def matches(self, e, text):
        return text in self.site_text(e)

    def open_entry(self, e):
        self.opened.append(e.host)

    def count_note(self):
        return "Pages shown."


class Activity(unittest.TestCase):
    def cell(self, tab, role=Qt.DisplayRole):
        return tab.req_model.data(tab.req_model.index(0, 2), role)

    def test_as_shipped(self):
        t = ActivityTab(FakeCollector())
        t.set_child(CHILD)
        self.assertEqual(self.cell(t), "www.bbc.co.uk")
        self.assertIsNone(self.cell(t, Qt.ToolTipRole))
        self.assertIn("1 loaded.  HTTPS shows the site name only", t.count_label.text())
        t.search.setText("news")
        self.assertEqual(t.req_model.rowCount(), 0)
        t.search.setText("bbc")
        t.req_view.sortByColumn(2, Qt.DescendingOrder)
        self.assertEqual(t.req_model.rowCount(), 1)
        t.req_view.doubleClicked.emit(t.req_model.index(0, 2))     # does nothing, no error

    def test_connected(self):
        t = Pages(FakeCollector())
        t.set_child(CHILD)
        t.search.setText("news")
        self.assertEqual(self.cell(t), "www.bbc.co.uk - news")
        self.assertEqual(self.cell(t, Qt.ToolTipRole), "words")
        t.req_view.doubleClicked.emit(t.req_model.index(0, 2))
        self.assertEqual(t.opened, ["www.bbc.co.uk"])
        self.assertTrue(t.count_label.text().endswith("Pages shown."))


class Collecting(unittest.TestCase):
    def fetch(self, cls, history=None):
        remote = mock.Mock()
        remote.log_start.return_value = {"ino": "1", "offset": 9, "lines": [LINE % time.time()]}
        store = SimpleNamespace(children=[CHILD])
        c = cls(SimpleNamespace(get=lambda _c: remote), store)
        c.timer.stop()
        with mock.patch.object(collector, "run_bg", lambda job, ok, err, quiet: ok(job())):
            c._fetch(CHILD, c.activity("c1"), history)
        return c

    def test_as_shipped(self):
        a = self.fetch(collector.Collector).activity("c1")
        self.assertEqual((len(a.entries), a.ino, a.offset, a.last_error), (1, "1", 9, ""))

    def test_connected(self):
        kept = []

        class Mine(collector.Collector):
            def fetch_extra(self, remote, child, history):
                return [child.id, history]

            def keep_extra(self, child_id, extra):
                kept.append((child_id, extra))
        self.fetch(Mine, (50, True))
        self.assertEqual(kept, [("c1", ["c1", (50, True)])])


# A plain function, not a Mock: Ubuntu 26.04's PySide6 (6.10) crashes when a
# signal is connected in a class that has a Mock among its attributes.
NO_WELCOME = mock.patch.object(app_mod.MainWindow, "_welcome", lambda _self: None)
WINDOWS = []      # kept until the end: the app itself never deletes its window either


def finish():
    """Leave as the app does (app.main): without tearing the windows down."""
    for w in WINDOWS:
        w.collector.stop_all()
        w._finish_close()


class Window(unittest.TestCase):
    def test_own_classes_and_folder(self):
        class Mine(app_mod.MainWindow):
            activity_class = Pages
            rules_class = type("Rules", (app_mod.RulesTab,), {})
            controls_class = type("Controls", (app_mod.ControlsTab,), {})

            def about_html(self):
                return "mine"
        with mock.patch.object(config_store, "SETTINGS_FOLDERS", ("Mine", "mine")), \
                NO_WELCOME:
            w = Mine()
        WINDOWS.append(w)
        self.assertIsInstance(w.activity, Pages)
        self.assertIsInstance(w.rules, Mine.rules_class)
        self.assertIsInstance(w.controls, Mine.controls_class)
        self.assertIn(os.path.basename(os.path.dirname(w.store.path)), ("Mine", "mine"))

    def test_as_shipped(self):
        with NO_WELCOME:
            w = app_mod.MainWindow()
        WINDOWS.append(w)
        self.assertIs(type(w.activity), ActivityTab)
        self.assertIn(blighter_parent.__version__, w.about_html())
        self.assertIn("GNU General Public License", w.about_html())
        self.assertIn(os.path.basename(os.path.dirname(w.store.path)), ("BlighterRestrictor", "blighter-restrictor"))


def tearDownModule():
    finish()


if __name__ == "__main__":
    ok = unittest.main(exit=False).result.wasSuccessful()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if ok else 1)
