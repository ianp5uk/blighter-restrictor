# -----------------------------------------------------------------------------
# Blighter Restrictor - main window.
#
# Purpose: the application shell.  Left: the list of children with a light
# (since 1.4.8: green = the PC answers, nothing known wrong; amber = it
# answers but there is a problem - clock, can't log in - until fixed; grey =
# no answer or not checked yet; checked every 20 s, all PCs at once, and
# changed at once when a login works or fails) and Add / Edit / Remove /
# Test / Reconnect / Log out buttons.  Right: four tabs for the selected
# child -
#   Filters  - mode, allow/block lists, Allow Discord, home network, Apply
#              (last known filters shown, read-only, while a PC is offline)
#   Controls - Filtered / Block all / Open all; log the child out, restart
#              or shut down the PC (since 1.3.0; replaces Pause / Resume)
#   Activity - the Squid access log, filters, per-site summary
#   PC       - what is actually in force on the child's PC, health, Reload
#              Squid
# A status bar shows progress and errors, and "Working…" with a moving bar
# while the app waits for a PC.  A child under Block all or Open all is
# shown "- BLOCK ALL" / "- OPEN ALL" in red ("- SWITCHED OFF" if Blighter
# was switched off on the PC itself); the background activity collection
# keeps this up to date.
# "Log out" here closes the app's SSH session to the PC; logging the CHILD
# out of their PC is on the Controls tab.
# Children with an open SSH session are shown in bold.  Since 1.4.8 the app
# logs in to every child's PC at start (not only when one is selected), so
# clocks are checked and activity collected; a PC that doesn't answer just
# stays grey, and is logged in to when it comes on.  Each new login also
# checks that PC's clock at once (it may have restarted with a wrong one).
# Addresses: a child's PC is recognised by its SSH identity, so when DHCP
# gives it a new address the app finds it again on the home network and
# updates the list by itself (also for PCs found offline by the 20 s check,
# at most one search a minute each).  Reconnect is there for when it cannot
# (PC reinstalled, different network).
# Activity is collected in the background (collector.py) for every child
# the app is logged in to, until the parent logs out of that child.
# A PC listed twice (from before 1.2.4) is reported at start-up so the
# extra entry can be removed.
# Log out: "Log out" button (selected child), File > Log out of all PCs,
# and always when the app closes.  (No automatic log-out after idle minutes:
# that would stop activity being collected.)
# First run (no children yet): a short "Getting started" message - install
# this app first, then the child component on the child's PC, then Add.
# Help > Getting started shows it again; both say where to download the
# child component (software.sumtrol.uk/blighter-restrictor, since 1.4.7).
# Help > Documentation and Help > Privacy policy (since 1.4.7) open those
# pages on that site in the browser.
# Help > About shows the version, licence and donation links (Ko-fi, GitHub
# Sponsors).
# Text size: View > Larger / Smaller / Normal text (Ctrl +, Ctrl -, Ctrl 0),
# remembered between runs - for high-resolution screens.
# Look and feel (colours, buttons, cursor, Linux font/check boxes): style.py.
# Since 1.4.2 the app's shield icon sits at the top right, over the menu
# bar and the tab bar (BrandIcon; hidden if the window is too narrow).
# SVG pictures (the shield; Linux check boxes) need Qt's SVG library.  Since
# 1.4.7, on Windows only, it is loaded here (import of QtSvg) before any picture is drawn:
# in the MSIX (Store) package Windows does not search PATH for DLLs, so
# Qt's SVG add-ons could not find it and the shield silently went missing.
# The log line "shield icon: ok" / "MISSING" records the result.
# PC clocks (since 1.4.6): a child whose PC clock, time zone or automatic
# time setting is wrong is marked "- CLOCK: ..." in the list.  The Controls
# tab checks when it reads the PC; for every child the app is logged in to
# it is also checked in the background about hourly, and a PC set to be
# kept aligned has its clock set to this PC's if it is out.
# Closing (since 1.4.2): the app quits at once unless a change is still
# being sent to a PC (Apply, a Controls setting, login times...).  Then a
# "Shutting down" overlay with counting dots shows it is not frozen, and
# the app quits as soon as the change has gone.  Background work (activity
# collection, reads, searches for a PC) is cut off, never waited for.
# Starting (since 1.4.9): the window never waits invisibly for a locked
# keyring, and a second start shows the copy already running (startup.py).
# Connection points (since 1.4.9): a program built on this one can subclass
# MainWindow, name its own collector and Activity tab there, change the About
# text, and start with main(ItsWindow).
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
import time
from concurrent.futures import ThreadPoolExecutor

if sys.platform.startswith("win"):
    # Windows only (see above): Ubuntu packages QtSvg separately, and its
    # system Qt finds the SVG library without help.
    from PySide6 import QtSvg  # noqa: F401  (loads Qt6Svg.dll for Qt's SVG add-ons)

from PySide6.QtCore import QSize, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QFont, QFontDatabase, QIcon, QKeySequence,
                           QPainter, QPixmap)
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QSplitter,
                               QTableView, QTabWidget, QVBoxLayout, QWidget)

from . import APP_NAME, COPYRIGHT, LICENSE_NAME, __version__, release_kind, style
from . import discovery
from .activity_tab import ActivityTab
from .collector import Collector
from .config_store import Store, config_dir
from .controls_tab import ControlsTab, clock_report
from .dialogs import ChildDialog, ReconnectDialog, ask_password
from .pc_tab import PCTab, state_word
from .remote import RemoteManager, is_reachable, search_allowed, writes_in_flight
from .rules_tab import RulesTab
from .shared import domains
from .startup import OneCopy, PasswordReader, Waiting
from .workers import busy_signal, run_bg

ICON_PATH = os.path.join(os.path.dirname(__file__), "icon.svg")
SITE_URL = "https://software.sumtrol.uk/blighter-restrictor/"          # downloads, incl. the child component
DOCS_URL = "https://software.sumtrol.uk/blighter-restrictor/documentation/"
PRIVACY_URL = "https://software.sumtrol.uk/blighter-restrictor/privacy/"
GETTING_STARTED = (
    "<b>Getting started</b><br><br>"
    "1.  Install this app (Blighter Restrictor) on <b>your own</b> PC - done.<br>"
    "2.  On the child's PC, signed in as a parent (administrator), install the free Blighter "
    "child component: <b>BlighterChild-Setup</b> on Windows, or the <b>blighter-child</b> "
    "package and <b>sudo blighter-setup &lt;child's username&gt;</b> on Ubuntu.  Download it from "
    f"<a href='{SITE_URL}'>software.sumtrol.uk/blighter-restrictor</a> (on the child's PC, or "
    "copy it there).<br>"
    "3.  At the end it shows an address, the child's username and the admin login.  Back here, "
    "press <b>Add</b> and enter them.<br><br>"
    "That is all: you do not need to change any router settings.  If the child's PC gets a "
    "different address later, this app finds it again by itself.  Keep both PCs on the same "
    "home network.")
SCALES = [80, 90, 100, 110, 125, 150, 175, 200, 250, 300]


def _dot(colour):
    pm = QPixmap(14, 14)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(colour))
    p.setPen(Qt.NoPen)
    p.drawEllipse(1, 1, 12, 12)
    p.end()
    return QIcon(pm)


CLOSE_WAIT_LIMIT = 300     # seconds: the longest a change to a PC may take (see remote.py)


class BrandIcon(QLabel):
    """The shield icon at the top right, over the menu bar and the tab bar."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setToolTip(APP_NAME)
        self._size = 0

    def place(self, menubar, tabbar):
        """Size it to cover both bars and put it at the right; hide it if it
        would cover a menu or a tab."""
        win = self.parentWidget()
        top = menubar.mapTo(win, menubar.rect().topLeft()).y()
        bottom = tabbar.mapTo(win, tabbar.rect().bottomLeft()).y()
        size = max(16, bottom - top - 2)
        if size != self._size:
            dpr = self.devicePixelRatioF()
            pm = QIcon(ICON_PATH).pixmap(QSize(size, size), dpr)
            self.setPixmap(pm)
            self.setFixedSize(size, size)
            self._size = size
        x = win.width() - size - 8
        menu_end = max((menubar.actionGeometry(a).right() for a in menubar.actions()), default=0)
        tabs_end = tabbar.mapTo(win, tabbar.tabRect(tabbar.count() - 1).topRight()).x() if tabbar.count() else 0
        self.move(x, top + 1)
        self.setVisible(x > max(menu_end, tabs_end) + 12)
        self.raise_()


class ShuttingDown(QWidget):
    """Covers the window while a change is still being sent to a PC, so the
    app clearly hasn't frozen: "Shutting down" with dots counting 0 to 6."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet("ShuttingDown { background: rgba(0, 0, 0, 150); }")
        self.label = QLabel("", self)
        f = QFont(self.font())
        f.setPointSizeF(f.pointSizeF() * 1.8)
        f.setBold(True)
        self.label.setFont(f)
        self.label.setStyleSheet("color: white;")
        self.note = QLabel("Waiting for a change to finish reaching the PC.", self)
        self.note.setStyleSheet("color: white;")
        lay = QVBoxLayout(self)
        lay.addStretch()
        lay.addWidget(self.label, 0, Qt.AlignHCenter)
        lay.addWidget(self.note, 0, Qt.AlignHCenter)
        lay.addStretch()
        # Room for six dots so the text doesn't jump about.
        self.label.setMinimumWidth(self.label.fontMetrics().horizontalAdvance("Shutting down ......") + 4)
        self._dots = 0
        self._timer = QTimer(self, interval=350)
        self._timer.timeout.connect(self._step)
        self.hide()

    def _step(self):
        self.label.setText("Shutting down " + "." * self._dots)
        self._dots = (self._dots + 1) % 7

    def start(self):
        self.setGeometry(self.parentWidget().rect())
        self._dots = 0
        self._step()
        self._timer.start()
        self.show()
        self.raise_()


class MainWindow(QMainWindow):
    # Connection points (since 1.4.9): a subclass can use its own versions.
    collector_class = Collector
    activity_class = ActivityTab
    rules_class = RulesTab
    controls_class = ControlsTab
    pc_class = PCTab
    docs_url = DOCS_URL
    privacy_url = PRIVACY_URL

    child_moved = Signal(str)          # child id; emitted from the connecting thread
    child_link = Signal(str, str, str)  # child id, "online"/"offline"/"problem", message (1.4.8)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.setWindowIcon(QIcon(ICON_PATH))
        self.resize(1150, 720)
        self.store = Store()
        self.remotes = RemoteManager(self.store)
        self.remotes.changed.append(lambda c: self.child_moved.emit(c.id))
        self.child_moved.connect(self._child_moved)
        self.remotes.linked.append(lambda c, state, msg: self.child_link.emit(c.id, state, msg))
        self.child_link.connect(self._child_link)
        self.collector = self.collector_class(self.remotes, self.store, self)
        self.online = {}
        self.control = {}     # child id -> {"state", "by", "since", "bypassed"}, as last reported by the PC
        self.clock = {}       # child id -> clock problem in a few words ("" = none), since 1.4.6
        self.clock_checked = {}   # child id -> time.monotonic() of the last background clock check
        self.link = {}        # child id -> why the app can't log in to the PC ("" / absent = fine), 1.4.8
        # The light (since 1.4.8): green = the PC answers and nothing is known to be
        # wrong; amber = it answers but there is a problem (clock, can't log in),
        # until fixed; grey = no answer, or not checked yet.
        self.icons = {"green": _dot("#27ae60"), "amber": _dot("#e67e22"), "grey": _dot("#95a5a6")}
        self.current = None
        self.poll = None      # set once the children are shown (_start)

        # ---- children panel
        self.list = QListWidget()
        self.list.setIconSize(QSize(14, 14))
        self.list.currentItemChanged.connect(self._selected)
        self.list.itemDoubleClicked.connect(lambda *_: self.edit_child())
        b_add, b_edit, b_del, b_test = (QPushButton(t) for t in ("Add", "Edit", "Remove", "Test"))
        b_reconnect = QPushButton("Reconnect")
        b_reconnect.setToolTip("Find the selected child's PC again, or connect it at a new address "
                               "(for example after reinstalling Blighter on it)")
        b_reconnect.clicked.connect(self.reconnect_child)
        self.b_logout = QPushButton("Log out")
        self.b_logout.setToolTip("Close the SSH session to the selected child's PC (activity collection stops)")
        self.b_logout.clicked.connect(self.logout_child)
        b_add.clicked.connect(self.add_child)
        b_edit.clicked.connect(self.edit_child)
        b_del.clicked.connect(self.remove_child)
        b_test.clicked.connect(self.test_child)
        grid1, grid2, grid3 = QHBoxLayout(), QHBoxLayout(), QHBoxLayout()
        grid1.addWidget(b_add)
        grid1.addWidget(b_edit)
        grid2.addWidget(b_del)
        grid2.addWidget(b_test)
        grid3.addWidget(b_reconnect)
        grid3.addWidget(self.b_logout)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.addWidget(QLabel("<b>Children</b>"))
        ll.addWidget(self.list, 1)
        ll.addLayout(grid1)
        ll.addLayout(grid2)
        ll.addLayout(grid3)

        # ---- tabs
        self.rules = self.rules_class(self.remotes, self.store)
        self.activity = self.activity_class(self.collector)
        self.controls = self.controls_class(self.remotes)
        self.pc_tab = self.pc_class(self.remotes)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.rules, "Filters")
        self.tabs.addTab(self.controls, "Controls")
        self.tabs.addTab(self.activity, "Activity")
        self.tabs.addTab(self.pc_tab, "PC")
        self.tabs.currentChanged.connect(self._tab_changed)
        for t in (self.rules, self.controls, self.activity, self.pc_tab):
            t.status.connect(self.say)
        self.activity.add_domain.connect(self._add_domain)
        self.controls.control_known.connect(self._control_known)
        self.controls.clock_known.connect(self._clock_known)
        self.pc_tab.control_known.connect(self._control_known)
        self.collector.updated.connect(self._collected)

        split = QSplitter()
        split.addWidget(left)
        split.addWidget(self.tabs)
        split.setStretchFactor(1, 1)
        split.setChildrenCollapsible(False)
        split.splitterMoved.connect(lambda *_: self._place_brand())
        split.setHandleWidth(8)           # easier to grab
        split.setSizes([240, 900])
        self.setCentralWidget(split)
        self.brand = BrandIcon(self)
        self.shutting = ShuttingDown(self)
        self._closing = False
        self._close_started = 0.0

        # ---- menu
        m = self.menuBar().addMenu("&File")
        quit_act = QAction("&Quit", self, shortcut="Ctrl+Q")
        quit_act.triggered.connect(self.close)
        logout_all = QAction("&Log out of all PCs", self, shortcut="Ctrl+L")
        logout_all.triggered.connect(self.logout_all)
        m.addAction(logout_all)
        m.addSeparator()
        m.addAction(quit_act)
        v = self.menuBar().addMenu("&View")
        for text, keys, step in (("&Larger text", [QKeySequence.ZoomIn, "Ctrl+="], 1),
                                 ("&Smaller text", [QKeySequence.ZoomOut], -1),
                                 ("&Normal text size", ["Ctrl+0"], 0)):
            a = QAction(text, self)
            a.setShortcuts([QKeySequence(k) for k in keys])
            a.triggered.connect(lambda _=False, st=step: self.change_scale(st))
            v.addAction(a)
        h = self.menuBar().addMenu("&Help")
        start = QAction("&Getting started", self)
        start.triggered.connect(lambda: QMessageBox.information(self, "Getting started", GETTING_STARTED))
        h.addAction(start)
        docs = QAction("&Documentation", self)
        docs.triggered.connect(lambda: QDesktopServices.openUrl(QUrl(self.docs_url)))
        h.addAction(docs)
        privacy = QAction("&Privacy policy", self)
        privacy.triggered.connect(lambda: QDesktopServices.openUrl(QUrl(self.privacy_url)))
        h.addAction(privacy)
        about = QAction("&About", self)
        about.triggered.connect(self._about)
        h.addAction(about)

        app = QApplication.instance()
        self.base_point_size = app.font().pointSizeF()
        self.scale = self.store.get_setting("text_scale", 100)
        if self.scale not in SCALES:
            self.scale = 100
        self.apply_scale()

        # ---- "Working…" indicator: shown while the app waits for a PC, so a
        # parent can see it hasn't hung (Windows PCs take a few seconds).
        self.busy_label = QLabel("<b>Working…</b>")
        self.busy_bar = QProgressBar()
        self.busy_bar.setRange(0, 0)          # moving "busy" animation
        self.busy_bar.setMaximumWidth(140)
        self.busy_bar.setMaximumHeight(14)
        self.busy_bar.setTextVisible(False)
        for w in (self.busy_label, self.busy_bar):
            self.statusBar().addPermanentWidget(w)
            w.hide()
        busy_signal().connect(self._busy)

        # ---- the PC passwords first (since 1.4.9, see startup.py)
        self.waiting = Waiting(self)
        self.passwords = PasswordReader(self.store, self)
        self.passwords.finished.connect(self._start)
        if not self.store.children or self.passwords.start(1.0):
            self._start()
        else:
            self.centralWidget().setEnabled(False)
            self.waiting.again.connect(self.passwords.ask)
            self.waiting.without.connect(self._without_keyring)
            self.waiting.cover()

    def _without_keyring(self):
        self.passwords.cancel()
        self.store.without_keyring("locked")
        self._start()

    def _start(self):
        """The passwords are known: show the children and log in."""
        if self.poll:
            return
        self.waiting.hide()
        self.centralWidget().setEnabled(True)
        self.poll = QTimer(self, interval=20000)
        self._populate()
        self.poll.timeout.connect(self._check_online)
        self.poll.start()
        self._check_online()
        QTimer.singleShot(0, self._login_all)                  # since 1.4.8
        self.clock_timer = QTimer(self, interval=300_000)     # every 5 minutes: any check due?
        self.clock_timer.timeout.connect(self._check_clocks)
        self.clock_timer.start()
        if self.store.keyring_error:
            self.say(f"Keyring not available ({self.store.keyring_error}) - passwords kept for this session only.")
        elif not self.store.children:
            self.say("Add a child to get started.")
        QTimer.singleShot(0, self._warn_duplicates)
        if not self.store.children and not self.store.get_setting("welcome_shown"):
            QTimer.singleShot(0, self._welcome)

    # ---- helpers ------------------------------------------------------------------
    def say(self, msg):
        self.statusBar().showMessage(msg, 0)
        if hasattr(self, "b_logout"):
            self._refresh_labels()

    def _populate(self, select_id=None):
        self.list.blockSignals(True)
        self.list.clear()
        for c in self.store.children:
            it = QListWidgetItem()
            it.setData(Qt.UserRole, c.id)
            self._paint(it, c)
            self.list.addItem(it)
        self.list.blockSignals(False)
        target = select_id or (self.current.id if self.current else None)
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole) == target:
                self.list.setCurrentRow(i)
                return
        if self.list.count() and not self.current:
            self.list.setCurrentRow(0)
        elif not self.list.count():
            self._set_child(None)

    def _label(self, c):
        return c.label() + self._control_suffix(c.id) + self._clock_suffix(c.id) + self._link_suffix(c.id)

    def _link_suffix(self, cid):
        return "   - CAN'T LOG IN" if self.link.get(cid) else ""

    def _light(self, cid):
        if self.online.get(cid) is not True:
            return self.icons["grey"]
        return self.icons["amber" if self.link.get(cid) or self.clock.get(cid) else "green"]

    def _paint(self, it, c):
        """A child's line in the list: light, name and notes (red if any)."""
        it.setText(self._label(c))
        it.setIcon(self._light(c.id))
        red = self._control_suffix(c.id) or self._clock_suffix(c.id) or self._link_suffix(c.id)
        it.setForeground(QColor("#c0392b") if red else self.list.palette().text().color())

    def _login_all(self):
        """At start (since 1.4.8): log in to every child's PC, as selecting it
        does, so clocks are checked and activity collected without selecting
        each one.  A PC that doesn't answer just stays grey - no message; the
        collection retries and logs in when it comes on."""
        for c in list(self.store.children):
            if self.store.get_password(c):
                self.collector.start(c)
            else:
                self.link[c.id] = "No password stored - select the child to enter it."
                self._relabel(c.id)

    def _child_link(self, child_id, state, message):
        """A login to a child's PC worked or failed (since 1.4.8)."""
        if state == "online":
            self.online[child_id] = True
            self.link.pop(child_id, None)
            self.clock_checked.pop(child_id, None)      # check its clock now, not up to an hour later
            QTimer.singleShot(0, self._check_clocks)
        elif state == "offline":
            self.online[child_id] = False
        else:
            self.link[child_id] = message
        self._relabel(child_id)
        self._refresh_labels()

    def _clock_suffix(self, cid):
        problem = self.clock.get(cid)
        return f"   - CLOCK: {problem}" if problem else ""

    def _relabel(self, child_id):
        for i in range(self.list.count()):
            it = self.list.item(i)
            c = self._child_by_id(it.data(Qt.UserRole))
            if c and c.id == child_id:
                self._paint(it, c)

    def _clock_known(self, child_id, problem):
        self.clock_checked[child_id] = time.monotonic()
        if self.clock.get(child_id, "") != problem:
            self.clock[child_id] = problem
            self._relabel(child_id)

    def _check_clocks(self):
        """About hourly, for each child the app is logged in to: read the PC's
        time, mark the list, and set the clock if it is kept aligned and out."""
        for c in list(self.store.children):
            if not self.remotes.is_connected(c):
                continue
            last = self.clock_checked.get(c.id)
            if last is not None and time.monotonic() - last < 3300:
                continue
            self.clock_checked[c.id] = time.monotonic()

            def job(c=c):
                remote = self.remotes.get(c)
                sent = time.time()
                data = remote.get()
                rep = clock_report(data.get("login"), sent, time.time(), c.name, data.get("platform", ""))
                if rep["fix"]:
                    sent = time.time()
                    try:
                        res = remote.clock_set(time.time())
                    except Exception as e:                  # since 1.4.8: say so, not silently
                        print(f"clock fix failed: {c.name}: {e}", file=sys.stderr, flush=True)
                        rep["problem"] = "clock fix failed"
                        rep["fix"] = False
                        return rep
                    rep = clock_report(res.get("login") or data.get("login"), sent, time.time(), c.name,
                                       data.get("platform", ""))
                    rep["fix"] = False
                return rep

            run_bg(job, lambda rep, c=c: self._clock_known(c.id, rep["problem"]), quiet=True)

    def _control_suffix(self, cid):
        info = self.control.get(cid) or {}
        if info.get("bypassed"):
            return "   - SWITCHED OFF"
        state = info.get("state")
        if state == domains.CONTROL_OPEN:
            return "   - OPEN ALL"
        if state == domains.CONTROL_BLOCK:
            return "   - BLOCK ALL"
        return ""

    def _busy(self, n):
        for w in (self.busy_label, self.busy_bar):
            w.setVisible(n > 0)

    def _collected(self, child_id):
        """Background collection: the PC's replies say what the Controls switch is."""
        a = self.collector.activity(child_id)
        if a.control:
            self._control_known(child_id, dict(a.control, bypassed=a.bypassed))

    def _control_known(self, child_id, info):
        info = {k: info.get(k) for k in ("state", "by", "since", "bypassed")}
        if self.control.get(child_id) == info:
            return
        self.control[child_id] = info
        for i in range(self.list.count()):
            it = self.list.item(i)
            c = self._child_by_id(it.data(Qt.UserRole))
            if c and c.id == child_id:
                self._paint(it, c)
        if self.current and self.current.id == child_id:
            self.rules.show_control(info)

    def _refresh_labels(self):
        """Logged-in children are shown in bold (tooltip says so)."""
        for i in range(self.list.count()):
            it = self.list.item(i)
            c = self._child_by_id(it.data(Qt.UserRole))
            if c:
                on = self.remotes.is_connected(c)
                f = it.font()
                f.setBold(on)
                it.setFont(f)
                reach = "Online" if self.online.get(c.id) else "Not reachable"
                it.setToolTip(reach + (" - logged in (SSH session open)" if on else " - not logged in")
                              + (f"\n{self.link[c.id]}" if self.link.get(c.id) else ""))
        self.b_logout.setEnabled(bool(self.current and self.remotes.is_connected(self.current)))

    def _welcome(self):
        if "--self-test" in sys.argv:
            return
        self.store.set_setting("welcome_shown", True)
        QMessageBox.information(self, "Welcome to Blighter Restrictor", GETTING_STARTED)

    def _child_moved(self, child_id):
        """A child's PC was found at a new address (or its identity saved)."""
        for i in range(self.list.count()):
            it = self.list.item(i)
            c = self._child_by_id(it.data(Qt.UserRole))
            if c and c.id == child_id:
                self.online[c.id] = True
                self._paint(it, c)
        self._refresh_labels()

    # ---- text size ---------------------------------------------------------------
    def change_scale(self, step):
        if step == 0:
            self.scale = 100
        else:
            i = SCALES.index(self.scale) + step
            self.scale = SCALES[max(0, min(len(SCALES) - 1, i))]
        self.store.set_setting("text_scale", self.scale)
        self.apply_scale()
        self.say(f"Text size {self.scale}%")

    def apply_scale(self):
        app = QApplication.instance()
        size = self.base_point_size * self.scale / 100
        f = QFont(app.font())
        f.setPointSizeF(size)
        app.setFont(f)
        style.apply_stylesheet(app)       # check boxes / buttons follow the text size
        mono = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        mono.setPointSizeF(size)
        for w in self.findChildren(QPlainTextEdit):
            w.setFont(mono)
        row = self.fontMetrics().height() + 8
        for t in self.findChildren(QTableView):
            t.setFont(f)
            t.verticalHeader().setDefaultSectionSize(row)
        icon = max(14, int(14 * self.scale / 100))
        self.list.setIconSize(QSize(icon, icon))
        QTimer.singleShot(0, self._place_brand)       # the bars change height with the text

    def _child_by_id(self, cid):
        return next((c for c in self.store.children if c.id == cid), None)

    def _check_online(self):
        kids = list(self.store.children)

        def job():
            res, moved = {}, []
            # All at once (since 1.4.8): one PC that doesn't answer no longer delays the others.
            with ThreadPoolExecutor(max_workers=max(1, min(16, len(kids)))) as pool:
                for c, up in zip(kids, pool.map(lambda c: is_reachable(c.ip, c.port), kids)):
                    res[c.id] = up
            for c in kids:
                # Not at its last address: look for it (at most once a minute per child).
                if not res[c.id] and c.host_key and search_allowed(c.id):
                    ip = discovery.find_pc(c.host_key, c.ip, c.port)
                    if ip and ip != c.ip:
                        moved.append((c.name, c.ip, ip))
                        c.ip = ip
                        res[c.id] = True
            if moved:
                self.store.save()
            return res, moved

        def ok(result):
            res, moved = result
            self.online.update(res)
            for i in range(self.list.count()):
                it = self.list.item(i)
                c = self._child_by_id(it.data(Qt.UserRole))
                if c:
                    self._paint(it, c)
            for name, old, new in moved:
                self.say(f"{name}'s PC has a new address ({new}, was {old}) - updated.")
            self._refresh_labels()

        run_bg(job, ok, quiet=True)

    def _selected(self, item, _prev=None):
        child = self._child_by_id(item.data(Qt.UserRole)) if item else None
        if child is self.current:
            return
        if self.rules.is_dirty():
            r = QMessageBox.question(self, "Unsaved changes",
                                     f"Discard unsaved filter changes for {self.current.name}?")
            if r != QMessageBox.Yes:
                self.list.blockSignals(True)
                self._populate(self.current.id)
                self.list.blockSignals(False)
                return
        self._set_child(child)

    def _set_child(self, child):
        self.current = child
        if child and not self.store.get_password(child):
            ask_password(self, self.store, child)
        if child and self.store.get_password(child):
            self.collector.start(child)        # selecting a child logs in to their PC
        self.rules.set_child(child)
        if child:
            self.rules.show_control(self.control.get(child.id))
        self.controls.set_child(child)
        self.activity.set_child(child)
        self.pc_tab.set_child(child)
        self._tab_changed(self.tabs.currentIndex())

    def _tab_changed(self, index):
        if not self.current:
            return
        w = self.tabs.widget(index)
        if w is self.pc_tab:
            self.pc_tab.refresh()
        elif w is self.controls:
            self.controls.refresh()

    def _add_domain(self, which, domain):
        self.say(self.rules.add_domain(which, domain))
        self.tabs.setCurrentWidget(self.rules)

    def _warn_duplicates(self):
        dups = self.store.duplicates()
        if not dups:
            return
        lines = "\n".join(f"  {c.name} ({c.ip}, user {c.child_user}) - same PC as {e.name}"
                          for c, e in dups)
        QMessageBox.warning(self, "PC listed more than once",
                            "These entries are for a PC that is already in the list:\n\n"
                            f"{lines}\n\nTwo entries for one PC confuse each other.  Select the "
                            "extra entry and press Remove (this changes nothing on the PC).")

    # ---- actions -------------------------------------------------------------------
    def add_child(self):
        d = ChildDialog(self.store, parent=self)
        if d.exec():
            self.current = None
            self._populate(d.saved_child.id)
            self._check_online()

    def edit_child(self):
        if not self.current:
            return
        d = ChildDialog(self.store, self.current, parent=self)
        if d.exec():
            self.remotes.drop(self.current)
            self.collector.stop(self.current.id)
            self.current = None
            self._populate(d.saved_child.id)
            self._check_online()

    def remove_child(self):
        c = self.current
        if not c:
            return
        r = QMessageBox.question(self, "Remove child",
                                 f"Remove {c.name} from this app?\n\nThis does not change anything "
                                 "on the PC - its filtering stays as it is.")
        if r == QMessageBox.Yes:
            self.collector.forget(c.id)
            self.remotes.drop(c)
            self.store.remove(c)
            self.current = None
            self._populate()

    def logout_child(self):
        c = self.current
        if not c:
            return
        self.collector.stop(c.id)
        self.remotes.drop(c)
        self._refresh_labels()
        self.say(f"Logged out of {c.name}'s PC - activity is no longer being collected.")

    def logout_all(self):
        self.collector.stop_all()
        self.remotes.close_all()
        self._refresh_labels()
        self.say("Logged out of all PCs - activity is no longer being collected.")

    def reconnect_child(self):
        c = self.current
        if not c:
            return
        if self.rules.is_dirty():
            r = QMessageBox.question(self, "Unsaved changes",
                                     f"Discard unsaved filter changes for {c.name}?")
            if r != QMessageBox.Yes:
                return
        d = ReconnectDialog(self.store, c, parent=self)
        if d.exec():
            self.remotes.drop(c)
            self.collector.stop(c.id)
            self.online[c.id] = True
            self.current = None
            self._populate(c.id)
            self.say(f"Reconnected to {c.name}'s PC at {c.ip}.")
            self._check_online()

    def test_child(self):
        c = self.current
        if not c:
            return
        self.say(f"Testing connection to {c.name}'s PC (this can take up to a minute)…")

        def ok(st):
            self.say(f"{c.name}: connected - Squid {state_word(st, 'squid_running', 'running', 'NOT running')}, "
                     f"firewall {state_word(st, 'firewall_active', 'active', 'NOT active')}"
                     + (".  WARNING: the child is an administrator on that PC."
                        if st.get("child_is_admin") else "."))

        self.collector.start(c)
        run_bg(lambda: self.remotes.get(c).status(), ok, self.say)

    def _about(self):
        QMessageBox.about(self, APP_NAME, self.about_html())

    def about_html(self):
        return (f"<b>{APP_NAME} {__version__}</b><br>Monitor and restrict web access on "
                "children's Ubuntu and Windows PCs using Squid.<br><br>"
                "Free to use - donations welcome: "
                "<a href='https://ko-fi.com/ianp5'>Ko-fi</a> or "
                "<a href='https://github.com/sponsors/ianp5uk'>GitHub Sponsors</a>.<br><br>"
                f"{COPYRIGHT}<br>Licensed under the {LICENSE_NAME}. "
                "This program comes with ABSOLUTELY NO WARRANTY. It is free "
                "software: you may redistribute and modify it under the terms of "
                "that licence (<a href='https://www.gnu.org/licenses/gpl-3.0.html'>"
                "gnu.org/licenses/gpl-3.0</a>); anyone who distributes it must also "
                "provide the complete source code.<br><br>Settings: "
                f"{self.store.path}"
                + (f"<br><br><small style='color:gray'>{release_kind()}</small>" if release_kind() else ""))

    def _place_brand(self):
        self.brand.place(self.menuBar(), self.tabs.tabBar())
        if self.shutting.isVisible():
            self.shutting.setGeometry(self.rect())

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._place_brand()
        if hasattr(self, "waiting") and self.waiting.isVisible():
            self.waiting.cover()

    def showEvent(self, ev):
        super().showEvent(ev)
        QTimer.singleShot(0, self._place_brand)

    def closeEvent(self, ev):
        if self._closing == "done":     # the wait is over; Qt 6's quit() closes windows again
            ev.accept()
            return
        if self._closing:               # already waiting for a change to reach a PC
            ev.ignore()
            return
        if self.rules.is_dirty():
            r = QMessageBox.question(self, "Unsaved changes", "Quit and discard unsaved filter changes?")
            if r != QMessageBox.Yes:
                ev.ignore()
                return
        self.collector.stop_all()
        if writes_in_flight():
            # A change is still on its way to a PC: wait for it, visibly.
            self._closing = True
            self._close_started = time.monotonic()
            self.shutting.start()
            self._close_timer = QTimer(self, interval=100)
            self._close_timer.timeout.connect(self._close_when_sent)
            self._close_timer.start()
            ev.ignore()
            return
        self._finish_close()
        ev.accept()

    def _close_when_sent(self):
        if writes_in_flight() and time.monotonic() - self._close_started < CLOSE_WAIT_LIMIT:
            return
        self._close_timer.stop()
        self._closing = "done"
        self._finish_close()
        QApplication.quit()

    def come_forward(self, token=""):
        """The app was started again (since 1.4.9): show this window instead.
        `token` is the desktop's permission for that (Wayland)."""
        if token:
            os.environ["XDG_ACTIVATION_TOKEN"] = token
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def _finish_close(self):
        """Cut off background work: queued jobs dropped, connections closed
        without waiting.  main() then exits without waiting for threads."""
        QThreadPool.globalInstance().clear()
        self.remotes.abort_all()


def _windowed_logging():
    """The Windows build has no console (sys.stderr is None), so send output
    to a log file in the settings folder - useful when something goes wrong."""
    if sys.stderr is None or sys.stdout is None:
        log = open(os.path.join(config_dir(), "blighter-restrictor.log"), "a",
                   encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log


def main(window_class=MainWindow):
    _windowed_logging()
    if "--self-test" in sys.argv:
        print("self-test: starting", flush=True)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("blighter-restrictor")
    style.setup(app)
    copy = OneCopy(config_dir())
    if "--self-test" not in sys.argv:
        if copy.other_shown():
            print("already running: its window has been brought forward", flush=True)
            return
        copy.listen()
    win = window_class()
    copy.show.connect(win.come_forward)
    shield = QIcon(ICON_PATH).pixmap(QSize(32, 32))
    print(f"shield icon: {'MISSING' if shield.isNull() else 'ok'}", flush=True)
    app.aboutToQuit.connect(win.remotes.abort_all)
    win.show()
    if "--self-test" in sys.argv:  # used by the Windows build to check the exe starts
        print("self-test: window shown", flush=True)
        QTimer.singleShot(3000, app.quit)
    code = app.exec()
    copy.stop()
    # Don't wait for background threads still finishing a cut-off read or a
    # network search: give them a moment, then leave.  (Settings are always
    # saved straight away, and the store's lock makes sure no save is half done.)
    QThreadPool.globalInstance().waitForDone(1000)
    with win.store._lock:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
