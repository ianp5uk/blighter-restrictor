# -----------------------------------------------------------------------------
# Blighter Restrictor - a warning on the child's screen (since 1.4.2;
# replaces 1.4.0's blighter-warning.ps1).
#
# Purpose: show one message box, on top of other windows, in the child's
# own session: "Login time ends in 5 minutes..." or "This PC will shut down
# in 15 minutes...".  blighter-apply.py starts it there through a one-off
# scheduled task running as the child (Windows Home has no msg.exe).  It
# runs under the bundled pythonw.exe, which has no console, so no terminal
# window appears behind the box (Windows Terminal ignored PowerShell's
# -WindowStyle Hidden).  The text arrives base64-encoded so no quoting can
# go wrong; it is always Blighter's own wording, never anything typed by a
# person.
#
# Usage: pythonw.exe -I blighter-warning.py <base64 UTF-8 text>
#
# Copyright (C) 2026 Ian Packer
# SPDX-License-Identifier: GPL-3.0-or-later
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the Free
# Software Foundation, either version 3 of the License, or (at your option)
# any later version.  It is distributed WITHOUT ANY WARRANTY; see the
# LICENSE file or <https://www.gnu.org/licenses/> for details.
# -----------------------------------------------------------------------------
import base64
import sys

TITLE = "Blighter Restrictor"
MB_OK = 0x0
MB_ICONWARNING = 0x30
MB_SYSTEMMODAL = 0x1000      # stays above other windows
MB_SETFOREGROUND = 0x10000
MB_TOPMOST = 0x40000


def message(argv):
    """The decoded warning text (an empty or bad argument gives a plain note)."""
    try:
        text = base64.b64decode(argv[1], validate=True).decode("utf-8").strip()
    except Exception:
        text = ""
    return text or "A message from Blighter Restrictor."


def main(argv):
    text = message(argv)
    if "--print" in argv:            # used by the tests: no box, just the text
        print(text)
        return 0
    import ctypes
    ctypes.windll.user32.MessageBoxW(None, text, TITLE,
                                     MB_OK | MB_ICONWARNING | MB_SYSTEMMODAL | MB_SETFOREGROUND | MB_TOPMOST)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
