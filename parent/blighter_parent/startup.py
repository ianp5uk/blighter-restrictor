# -----------------------------------------------------------------------------
# Blighter Restrictor - starting up without getting stuck or starting twice.
#
# Purpose (all since 1.4.9):
#   OneCopy         only one copy of the app runs for each settings folder.
#                   Starting it again brings the running one's window forward.
#                   The copies talk through a socket (Linux) or named pipe
#                   (Windows) that only carries the word "show".
#   PasswordReader  reads the PC passwords from the system's password store in
#                   the background.  If the store (the keyring on Linux) is
#                   locked, asking for a password waits, without limit, for
#                   the user to unlock it; on the window's own thread that
#                   left the app running with nothing on the screen.
#   Waiting         covers the window meanwhile and says what it waits for.
# The store is also checked every 2 seconds, because its own request can be
# lost or hidden: however it gets unlocked (typing the password at the lock
# screen does it too), the app then carries on by itself.
#
# Copyright (C) 2026 Ian Packer
# SPDX-License-Identifier: GPL-3.0-or-later
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the Free
# Software Foundation, either version 3 of the License, or (at your option)
# any later version.  It is distributed WITHOUT ANY WARRANTY; see the
# LICENSE file or <https://www.gnu.org/licenses/> for details.
# -----------------------------------------------------------------------------

import hashlib
import os
import sys
import threading
import time
from multiprocessing.connection import Client, Listener

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

WINDOWS = sys.platform.startswith("win")


class OneCopy(QObject):
    show = Signal(str)        # the app was started again; the desktop's permission to come forward

    def __init__(self, folder):
        super().__init__()
        name = "blighter-" + hashlib.sha256(os.path.abspath(folder).encode()).hexdigest()[:16]
        self.address = rf"\\.\pipe\{name}" if WINDOWS else os.path.join(
            os.environ.get("XDG_RUNTIME_DIR") or folder, name + ".sock")
        self._listener = None

    def other_shown(self):
        """True if a copy is running already: it has been asked to come forward."""
        try:
            with Client(self.address) as c:
                if WINDOWS:      # let the other copy put its window in front of this one's
                    import ctypes
                    ctypes.windll.user32.AllowSetForegroundWindow(-1)
                c.send_bytes(b"show " + os.environ.get("XDG_ACTIVATION_TOKEN", "").encode())
                return c.poll(3) and c.recv_bytes(100) == b"ok"
        except (OSError, EOFError):
            return False

    def listen(self):
        """Answer later copies.  If that can't be set up, the app just runs without it."""
        try:
            if not WINDOWS and os.path.exists(self.address):
                os.unlink(self.address)         # left by a copy that was cut off
            self._listener = Listener(self.address)
        except OSError as e:
            print(f"one copy: not available ({e})", flush=True)
            return
        threading.Thread(target=self._answer, args=(self._listener,), daemon=True).start()

    def _answer(self, listener):
        while self._listener is listener:
            try:
                with listener.accept() as c:
                    word, _, token = c.recv_bytes(1000).decode("utf-8", "replace").partition(" ")
                    if word == "show" and self._listener is listener:
                        self.show.emit(token)
                        c.send_bytes(b"ok")
            except (OSError, EOFError):
                time.sleep(0.2)

    def stop(self):
        """The window has closed: a new copy may start from now on."""
        listener, self._listener = self._listener, None
        if listener and not WINDOWS:
            listener.close()


def store_locked():
    """True / False: is the Linux keyring locked?  None = can't tell (or Windows)."""
    if WINDOWS:
        return None
    try:
        import secretstorage
        bus = secretstorage.dbus_init()
        try:
            return secretstorage.Collection(bus, "/org/freedesktop/secrets/aliases/default").is_locked()
        finally:
            bus.close()
    except Exception:
        return None


class PasswordReader(QObject):
    finished = Signal()       # the passwords have been read (or there is no usable store)

    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.store = store
        self._done = threading.Event()
        self._lock = threading.Lock()

    def start(self, wait):
        """Begin reading; True if finished within `wait` seconds.  `finished`
        is sent in either case."""
        self.ask()
        if self._done.wait(wait):
            return True
        threading.Thread(target=self._watch, daemon=True).start()
        return False

    def ask(self):
        threading.Thread(target=self._read, daemon=True).start()

    def cancel(self):
        """Carry on without the store."""
        with self._lock:
            self._done.set()

    def _read(self):
        try:
            found, error = self.store.read_all(), None
        except Exception as e:
            if store_locked():
                return               # its request was closed: _watch and "Ask again" go on
            found, error = {}, str(e)
        with self._lock:
            if self._done.is_set():
                return
            self.store.keep(found, error)
            self._done.set()
        self.finished.emit()

    def _watch(self):
        while not self._done.wait(2):
            if store_locked() is False:
                self._read()


class Waiting(QWidget):
    """Covers the window until the password store is unlocked."""
    again = Signal()
    without = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet("Waiting { background: rgba(0, 0, 0, 190); } Waiting QLabel { color: white; }")
        self.title = QLabel("Waiting for you to unlock the keyring")
        f = self.title.font()
        f.setPointSizeF(f.pointSizeF() * 1.6)
        f.setBold(True)
        self.title.setFont(f)
        note = QLabel("The passwords for the children's PCs are kept in this computer's keyring, which is locked.\n"
                      "Type your password in the box that asks for it (usually the one you log in with).\n\n"
                      "No box? Lock the screen, then unlock it by typing your password.\n"
                      "This window carries on by itself once the keyring is unlocked.")
        note.setAlignment(Qt.AlignHCenter)
        b_again, b_without = QPushButton("Ask again"), QPushButton("Carry on without it")
        b_without.setToolTip("You will be asked for each PC's admin password, for this session only")
        b_again.clicked.connect(self.again)
        b_without.clicked.connect(self.without)
        self.buttons = QWidget()
        row = QHBoxLayout(self.buttons)
        row.addWidget(b_again)
        row.addWidget(b_without)
        lay = QVBoxLayout(self)
        lay.addStretch()
        lay.addWidget(self.title, 0, Qt.AlignHCenter)
        lay.addSpacing(10)
        lay.addWidget(note, 0, Qt.AlignHCenter)
        lay.addSpacing(10)
        lay.addWidget(self.buttons, 0, Qt.AlignHCenter)
        lay.addStretch()
        self.hide()

    def cover(self):
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
