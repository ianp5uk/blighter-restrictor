# -----------------------------------------------------------------------------
# Blighter Restrictor - parent application package.
# Purpose: package marker and the single place the version number is defined
# (used by the window title and both package build scripts), and (since
# 1.4.8) which Windows release is running - the Microsoft Store's MSIX or the
# Setup installer - shown in About and startup.log so the two can't be confused.
#
# Copyright (C) 2026 Ian Packer
# SPDX-License-Identifier: GPL-3.0-or-later
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the Free
# Software Foundation, either version 3 of the License, or (at your option)
# any later version.  It is distributed WITHOUT ANY WARRANTY; see the
# LICENSE file or <https://www.gnu.org/licenses/> for details.
# -----------------------------------------------------------------------------
import sys

__version__ = "1.4.9"
APP_NAME = "Blighter Restrictor"
# Settings folder names: (Windows, under %APPDATA%), (Linux, under ~/.config).
# A program built on this one can set its own before importing the rest (since 1.4.9).
SETTINGS_FOLDERS = ("BlighterRestrictor", "blighter-restrictor")
COPYRIGHT = "Copyright (C) 2026 Ian Packer"
LICENSE_NAME = "GNU General Public License v3.0 or later"


def release_kind():
    """'MSIX packaged release', 'Setup installer release', or '' (Ubuntu, or
    run from source).  Windows itself says whether this process has a
    package identity, which only the MSIX gives it."""
    if not sys.platform.startswith("win") or not getattr(sys, "frozen", False):
        return ""
    try:
        import ctypes
        length = ctypes.c_uint32(0)
        rc = ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)
        return "Setup installer release" if rc == 15700 else "MSIX packaged release"  # 15700: no package
    except (OSError, AttributeError):
        return ""
