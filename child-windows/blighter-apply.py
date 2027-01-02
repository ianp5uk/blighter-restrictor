# -----------------------------------------------------------------------------
# Blighter Restrictor - child-PC helper for WINDOWS.
#
# Purpose: the command the parent app runs on a child's Windows PC over
# SSH, as the "blighter" administrator account.  It offers exactly the same
# commands and JSON replies as the Ubuntu helper (/usr/sbin/blighter-apply),
# so the parent app treats both systems alike.  It is started through
# blighter-apply.cmd with the private Python bundled in
# C:\ProgramData\BlighterChild\python, in isolated mode (-I).
#
# Unlike Ubuntu there is no sudo: an administrator's SSH session on Windows
# already has full rights.  The helper checks this and says so if not.
#
# Commands (output is JSON unless stated):
#   get                 current mode, allow list, block list and config text
#   status              Squid / firewall / proxy / child-account state
#   set                 read {"mode","allow","block"[,"discord","home_net","opera"]} JSON on stdin, validate,
#                       back up, write, check with "squid -k parse", reload
#                       Squid; restore the previous files if anything fails
#   reload              rewrite rules.conf from the saved lists and re-read
#                       config ("restart Squid on command")
#   log N [rotated]     plain text: last N lines of the Squid access log,
#                       optionally including older rotated logs
#   logstart N [rotated]  JSON: the last N lines plus the log position
#   lognext INO OFFSET  JSON: only the lines written since that position
#                       (see logtail.py) - the parent app collects activity
#                       with these without fetching lines twice
#   init                (used by blighter-setup.ps1) create default files
#   netinfo             the networks the PC is on now (for the home network setting)
#   filtered|block|open [local]
#                       the Controls tab's three-way switch (since 1.3.0):
#                       the filters apply / every site and Discord blocked
#                       (home network as its switch says) / EVERYTHING
#                       allowed out of the PC (since 1.4.1 the firewall lets
#                       every program out under Open all and Squid has no
#                       port limit).  The filters themselves are kept, and
#                       the browsers' proxy settings stay on, so browsing is
#                       always recorded.  "local" records that
#                       it was set on the PC itself ("Blighter Open All.cmd"
#                       / "Blighter Filtered.cmd") rather than by the parent
#                       app.  Any of the three also switches Blighter back on
#                       if an administrator switched it off completely for
#                       troubleshooting (blighter-system.ps1 off).  Replaces
#                       1.2.x's pause / resume.
#   logout              log the child's account out (unsaved work is lost)
#   shutdown / restart  switch the PC off / restart it, 5 seconds after
#                       replying (so the parent app gets the answer)
#   action logout|restart|shutdown 0|5|15
#                       the same, straight away (0) or after a warning on the
#                       child's screen at 5 and 1 minutes, or at 15, 5 and 1
#                       minutes (1 minute since 1.4.3); it counts elapsed
#                       time and ends with a restart or the child signing out
#                       (since 1.4.0).  "action cancel" cancels a waiting one
#   login-set           read the login times JSON on stdin (see lockout.py)
#                       and put it in force
#   extend HH:MM|end    extra time: the child may log in until HH:MM today
#   tick                the minute check run by the "Login times" task (as
#                       SYSTEM): lock / unlock the child's account, warnings,
#                       warned actions
#   clock-align on|off  (since 1.4.6) the parent's "Keep child system clock
#                       aligned with mine": on reads {"tz","tz_win"} JSON on
#                       stdin (the parent's time zone); see lockout.py
#   clock-set UNIXTIME  (since 1.4.6) set the clock to the parent's, only
#                       while it is kept aligned
#   release             unlock the child's account if Blighter locked it
#                       (used by blighter-setup.ps1 -Remove)
# Login times lock the child's account with Windows' own logon hours, set
# to "none" (Windows then refuses the sign-in with "Your account has time
# restrictions that keep you from signing in right now"), and unlock it by
# putting back the logon hours it had before (normally "all").  Only the
# recorded child account is ever locked - never an administrator, never
# "blighter".  Warnings appear in the child's session as a small Blighter
# message box (blighter-warning.py under the bundled pythonw.exe, so no
# console window shows; started there by a one-off task; msg.exe is
# missing on Windows Home).
#   banner              (since 1.4.0; used by blighter-setup.ps1 and
#                       Blighter-Details.cmd) rewrite ssh-banner in this
#                       folder, the one line the SSH server shows the
#                       "blighter" account before login, e.g.
#                       "Blighter child 1.4.0 · Jacks-Laptop · Windows 11 Home",
#                       so the parent app's "Find PCs" can recognise this PC
#                       without a password (this version, the PC's own name
#                       read now, the Windows edition)
#
# Connection points (since 1.4.9): a program built on this one can import
# this file as a module, fill in the EXTRA_... / FEATURES / ..._HOOKS lists
# below and call main().  They are empty here, so nothing changes.
#
# Copyright (C) 2026 Ian Packer
# SPDX-License-Identifier: GPL-3.0-or-later
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the Free
# Software Foundation, either version 3 of the License, or (at your option)
# any later version.  It is distributed WITHOUT ANY WARRANTY; see the
# LICENSE file or <https://www.gnu.org/licenses/> for details.
# -----------------------------------------------------------------------------

import ctypes
import ipaddress
import json
import os
import shutil
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import domains  # noqa: E402  (shared validation, same file as the parent app)
import blockpage  # noqa: E402  (neutral error pages, same file as the Ubuntu helper)
import logtail  # noqa: E402  (incremental log reading, same file as the Ubuntu helper)
import lockout  # noqa: E402  (login times and warned actions, same file as the Ubuntu helper)

VERSION = "1.4.9"
PLATFORM = "windows"
SERVICE = "squidsrv"            # service name used by Diladele's installer
CHILD_CONF = os.path.join(HERE, "child.conf")
SYSTEM_PS1 = os.path.join(HERE, "blighter-system.ps1")
STATE_DIR = os.path.join(HERE, "state")
CONTROL_FILE = os.path.join(STATE_DIR, "control")  # "open parent 2026-11-28 14:32:00"; missing = filtered
OFF_FLAG = os.path.join(STATE_DIR, "off")          # switched off completely (blighter-system.ps1 off)
LEGACY_PAUSED = os.path.join(STATE_DIR, "paused")  # 1.2.x "Pause Blighter Child.cmd" (= off)
LEGACY_OPEN = os.path.join(STATE_DIR, "open")      # 1.2.x parent app's Pause (now Open all)
LOGIN_DIR = os.path.join(STATE_DIR, "login")      # login times: schedule, extra time, warned action, lock state
PREV_HOURS = os.path.join(LOGIN_DIR, "previous-logon-hours")
WARNING_PY = os.path.join(HERE, "blighter-warning.py")
PYTHONW = os.path.join(HERE, "python", "pythonw.exe")     # no console window
TASK_PATH = "\\Blighter Restrictor\\"
LOGIN_TASK = TASK_PATH + "Login times"
ADMIN_USER = "blighter"
MAX_LOG_LINES = 100000
NO_WINDOW = 0x08000000          # CREATE_NO_WINDOW

# ---- Connection points (since 1.4.9), all empty here --------------------------
FEATURES = []          # names reported to the parent app by "get" and "status"
EXTRA_COMMANDS = {}    # command name -> function(list of arguments)
INIT_HOOKS = []        # functions run by "init" (each setup or upgrade), after the
                       # rule files are written and before Squid is started; an
                       # error makes setup stop and undo itself
TICK_HOOKS = []        # functions run by "tick" (every minute, as SYSTEM)
RELEASE_HOOKS = []     # functions run by "release" (removal of Blighter)


def run_hooks(hooks):
    """Run each function; one that fails doesn't stop the next.  Returns the errors."""
    errors = []
    for hook in hooks:
        try:
            hook()
        except Exception as e:
            errors.append(f"{getattr(hook, '__name__', 'hook')}: {e}")
    return errors


def squid_root():
    """Squid's install folder (also Cygwin's "/"), from the installer's registry key."""
    override = os.environ.get("BLIGHTER_SQUID_ROOT")   # used by tests only
    if override:
        return override
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"Software\Squid") as k:
            path = winreg.QueryValueEx(k, "InstallDir")[0]
            if path:
                return path.rstrip("\\/")
    except (ImportError, OSError):
        pass
    return r"C:\Squid"


ROOT = squid_root()
SQUID_EXE = os.path.join(ROOT, "bin", "squid.exe")
BASE = os.path.join(ROOT, "etc", "squid", "blighter")
MODE_FILE = os.path.join(BASE, "mode")
ALLOW_FILE = os.path.join(BASE, "allow.list")
BLOCK_FILE = os.path.join(BASE, "block.list")
RULES_FILE = os.path.join(BASE, "rules.conf")
DNS_FILE = os.path.join(BASE, "dns.conf")
PREV_DIR = os.path.join(BASE, ".previous")
ERR_DIR = os.path.join(BASE, "errors")
# Squid's own templates (read only to learn the page names).
STOCK_ERR_DIRS = (os.path.join(ROOT, "usr", "share", "squid", "errors", "templates"),
                  os.path.join(ROOT, "usr", "share", "squid", "errors", "en"))
SQUID_CONF = os.path.join(ROOT, "etc", "squid", "squid.conf")
LOG_DIR = os.path.join(ROOT, "var", "log", "squid")
MANAGED = (MODE_FILE, ALLOW_FILE, BLOCK_FILE, RULES_FILE)
# Squid itself sees the Cygwin form of these paths.
CYG_ALLOW = "/etc/squid/blighter/allow.list"
CYG_BLOCK = "/etc/squid/blighter/block.list"
CYG_CONF = "/etc/squid/squid.conf"
CYG_ERR = "/etc/squid/blighter/errors"

DEFAULT_ALLOW = """# Sites allowed when the mode is "Block all, allow some".
# One domain per line.  A leading dot means "this domain and all subdomains".
# (Discord is not in this list: it has its own "Allow Discord" switch.)
# A placeholder to show the format - replace it with the sites to allow.
.example.com
"""

DEFAULT_BLOCK = """# Sites blocked when the mode is "Allow all, block some".
# One domain per line.  A leading dot means "this domain and all subdomains".
# Game stores / launchers
.steampowered.com
.steamcommunity.com
.steamstatic.com
.epicgames.com
.roblox.com
"""


def out(obj, code=0):
    print(json.dumps(obj))
    sys.exit(code)


def read(path, default=""):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return default


def write(path, text):
    # newline="\n": Squid is a Cygwin program and expects Unix line endings.
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


# ---- Per-child switches, stored in child.conf -----------------------------------
#   ALLOW_VOICE_UDP   yes/no   Discord allowed (Squid rules + UDP 1541-1544, 19294-19344 and 50000-65535)
#   HOME_NET_ALLOWED  yes/no   home network access (firewall + Squid)
#   HOME_NETS         "192.168.18.0/24 ..."   the home network's subnet(s)
#   HOME_NET_NAME     the network's name when it was recorded (for display)
#   BLOCK_OPERA       yes/no   Opera downloads blocked in Squid (default yes)
def conf_value(key, default=""):
    for line in read(CHILD_CONF).splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            if k.strip() == key:
                return v.strip().strip('"')
    return default


def save_conf(values):
    """Set KEY="value" lines in child.conf (adding missing keys at the end)."""
    lines = read(CHILD_CONF).splitlines()
    for key, value in values.items():
        new = f'{key}="{value}"'
        for i, line in enumerate(lines):
            if not line.lstrip().startswith("#") and line.split("=", 1)[0].strip() == key:
                lines[i] = new
                break
        else:
            lines.append(new)
    write(CHILD_CONF, "\n".join(lines) + "\n")
    fix_conf_permissions()


def discord_allowed():
    """Discord allowed?  One setting covers the Squid rules AND the firewall's
    UDP 1541-1544, 19294-19344 and 50000-65535 opening for voice/video."""
    return conf_value("ALLOW_VOICE_UDP", "yes") != "no"


def opera_blocked():
    """Opera downloads blocked?  (Missing from child.conf = yes, so updated
    PCs get the block too.)"""
    return conf_value("BLOCK_OPERA", "yes") != "no"


def home_net():
    """The home network switch: {"allowed", "subnets", "name"}."""
    subnets, _, _ = domains.clean_subnets(conf_value("HOME_NETS").split())
    return {"allowed": conf_value("HOME_NET_ALLOWED", "yes") != "no",
            "subnets": subnets, "name": conf_value("HOME_NET_NAME")}


def parse_options(data):
    """Read the optional "discord" and "home_net" parts of a set request.
    Older parent apps send neither; then the PC's settings are kept.
    Returns (discord, home, errors, warnings)."""
    discord = data.get("discord")
    discord = discord_allowed() if discord is None else bool(discord)
    home = home_net()
    errors, warnings = [], []
    h = data.get("home_net")
    if isinstance(h, dict):
        subnets, errors, warnings = domains.clean_subnets([str(x) for x in h.get("subnets", [])])
        name = str(h.get("name", home["name"]))[:80].replace('"', "'")
        if subnets != home["subnets"] and "name" not in h:
            name = ""
        home = {"allowed": bool(h.get("allowed", home["allowed"])), "subnets": subnets, "name": name}
        if home["allowed"] and not subnets:
            warnings.append("Home network access is on but no home network is set - nothing extra is allowed.")
    return discord, home, [f"Home network: {e}" for e in errors], warnings


def fix_conf_permissions():
    pass   # C:\ProgramData\BlighterChild is locked by setup; files inherit that.


def is_bypassed():
    """Switched off completely by an administrator on the PC itself
    (blighter-system.ps1 off, for troubleshooting): firewall and proxy
    settings are back to normal, so Squid sees nothing."""
    return os.path.exists(OFF_FLAG) or os.path.exists(LEGACY_PAUSED)


def read_control():
    """{"state", "by", "since"}: the Controls tab's switch as stored on the PC.
    by is "parent" (the parent app) or "pc" (set on the PC itself)."""
    parts = read(CONTROL_FILE).split(None, 2)
    state = parts[0] if parts and parts[0] in domains.CONTROLS else domains.CONTROL_FILTERED
    if not parts and os.path.exists(LEGACY_OPEN):        # not migrated yet
        state = domains.CONTROL_OPEN
    by = parts[1] if len(parts) > 1 and parts[1] in ("parent", "pc") else "parent"
    since = parts[2].strip() if len(parts) > 2 else ""
    return {"state": state, "by": by, "since": since}


def control_state():
    return read_control()["state"]


def write_control(state, by):
    os.makedirs(STATE_DIR, exist_ok=True)
    write(CONTROL_FILE, f"{state} {by} {time.strftime('%Y-%m-%d %H:%M:%S')}\n")


def migrate_legacy():
    """1.2.x: the parent app's Pause and the local 'Pause Blighter Child.cmd'
    both become Open all (setup's 'enable' switches a local pause back on)."""
    if not os.path.exists(CONTROL_FILE) and (os.path.exists(LEGACY_OPEN) or os.path.exists(LEGACY_PAUSED)):
        write_control(domains.CONTROL_OPEN, "pc" if os.path.exists(LEGACY_PAUSED) else "parent")
    if os.path.exists(LEGACY_OPEN):
        os.remove(LEGACY_OPEN)


def system_ps1(action, timeout=120):
    return run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                "-File", SYSTEM_PS1, action], timeout=timeout)


def apply_firewall_options(timeout=120):
    """Make the firewall match child.conf and the Controls switch: the Discord
    voice and home network rules, and (since 1.4.1) whether outgoing traffic
    is allowed by default (Open all) or blocked (Filtered / Block all)."""
    return system_ps1("options", timeout=timeout)


def is_elevated():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return True   # not on Windows (tests)


def read_mode():
    m = read(MODE_FILE, domains.MODE_BLOCKLIST).strip()
    return m if m in domains.MODES else domains.MODE_BLOCKLIST


def render_rules(mode, allow_lines, block_lines, discord=None, home=None, opera=None):
    # The neutral error pages must exist before Squid reads this file.
    blockpage.write_pages(ERR_DIR, STOCK_ERR_DIRS)
    head = ("# Generated by Blighter Restrictor - do not edit by hand.\n"
            f"# Mode: {mode}\n" + blockpage.squid_lines(CYG_ERR))
    if discord is None:
        discord = discord_allowed()
    if home is None:
        home = home_net()
    if opera is None:
        opera = opera_blocked()
    control = control_state()
    if control != domains.CONTROL_FILTERED:
        # Block all / Open all: the filters are kept on disk but not used.
        return head + domains.control_rules(control, home["allowed"], home["subnets"])
    head += domains.home_net_rules(home["allowed"], home["subnets"])
    head += domains.opera_rules(opera)
    head += domains.discord_rules(discord)
    if mode == domains.MODE_ALLOWLIST:
        if domains.entries_only(allow_lines):
            return head + (f'acl blighter_allow dstdomain "{CYG_ALLOW}"\n'
                           "http_access allow localhost blighter_allow\n")
        return head + "# Allow list is empty: everything is blocked.\n"
    body = head
    if domains.entries_only(block_lines):
        body += (f'acl blighter_block dstdomain "{CYG_BLOCK}"\n'
                 "http_access deny blighter_block\n")
    return body + "http_access allow localhost\n"


def run(cmd, timeout=120):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace",
                           creationflags=NO_WINDOW if os.name == "nt" else 0)
    except FileNotFoundError as e:
        return 127, str(e)
    except subprocess.TimeoutExpired:
        return 124, f"{cmd[0]} timed out"
    return p.returncode, (p.stdout + p.stderr).strip()


def squid_parse():
    return run([SQUID_EXE, "-k", "parse", "-f", CYG_CONF])


def service_state():
    """'RUNNING', 'STOPPED', ... or 'MISSING'."""
    code, text = run(["sc.exe", "query", SERVICE])
    if code != 0:
        return "MISSING"
    for line in text.splitlines():
        if "STATE" in line:
            return line.split()[-1]
    return "UNKNOWN"


def squid_process_alive():
    code, text = run(["tasklist.exe", "/FI", "IMAGENAME eq squid.exe", "/NH"])
    return code == 0 and "squid.exe" in text.lower()


def squid_running():
    return service_state() == "RUNNING" and squid_process_alive()


def squid_check():
    """(running, why that is not known or "").  sc.exe's 1060: there is no such service."""
    for cmd, no in ((["sc.exe", "query", SERVICE], 1060), (["tasklist.exe", "/FI", "IMAGENAME eq squid.exe", "/NH"], 0)):
        code, text = run(cmd)
        if code not in (0, no):
            return False, _why(cmd[0], code, text)
    return squid_running(), ""


def _why(what, code, text):
    return f"{what} gave error {code}: {' '.join(text.split())[-200:]}".rstrip(": ")


def restart_service():
    run(["net.exe", "stop", SERVICE], timeout=60)
    code, msg = run(["net.exe", "start", SERVICE], timeout=60)
    return code == 0, msg


def squid_reload():
    """Reconfigure if running, otherwise (re)start the service.  Returns (ok, message)."""
    if squid_running():
        code, msg = run([SQUID_EXE, "-k", "reconfigure", "-f", CYG_CONF])
        if code == 0:
            time.sleep(1.5)
            if squid_process_alive():
                return True, msg
        # Signals between Cygwin processes can fail; a service restart always works.
        return restart_service()
    if service_state() == "RUNNING":       # service up but squid.exe died
        return restart_service()
    code, msg = run(["net.exe", "start", SERVICE], timeout=60)
    return code == 0, msg


def parse_errors(text):
    keep = [l for l in text.splitlines() if "ERROR" in l or "FATAL" in l or "WARNING" in l]
    return "\n".join(keep[-15:]) or text[-1500:]


def child_conf():
    conf = {}
    for line in read(CHILD_CONF).splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            conf[k.strip()] = v.strip().strip('"')
    return conf


def system_status():
    """Firewall / proxy / account checks done by blighter-system.ps1 (JSON)."""
    code, text = run(["powershell.exe", "-NoProfile", "-NonInteractive",
                      "-ExecutionPolicy", "Bypass", "-File", SYSTEM_PS1, "status"], timeout=120)
    start = text.find("{")
    try:
        if start >= 0:
            return json.loads(text[start:])
    except ValueError:
        pass
    why = _why("PowerShell", code, text)
    return {"firewall_rules": "Could not read firewall status:\n" + text[-1500:],
            "unknown": {k: why for k in ("firewall_active", "proxy_locked", "child_is_admin")}}


def cmd_get():
    out({
        "helper_version": VERSION,
        "features": list(FEATURES),
        "platform": PLATFORM,
        "mode": read_mode(),
        "allow": read(ALLOW_FILE).splitlines(),
        "block": read(BLOCK_FILE).splitlines(),
        "rules_conf": read(RULES_FILE),
        "squid_conf": read(SQUID_CONF),
        "discord": discord_allowed(),
        "home_net": home_net(),
        "opera": opera_blocked(),
        "control": read_control(),
        "bypassed": is_bypassed(),
        "login": engine().describe(),
    })


def cmd_status():
    child = child_conf()
    sysst = system_status()
    unknown = {k: v for k, v in (sysst.get("unknown") or {}).items() if v}
    running, why = squid_check()
    if why:
        unknown["squid_running"] = why
    _, ver = run([SQUID_EXE, "-v"])
    out({
        "helper_version": VERSION,
        "features": list(FEATURES),
        "platform": PLATFORM,
        "os_version": sysst.get("os_version", "Windows"),
        "elevated": is_elevated(),
        "child_user": child.get("CHILD_USER", "?"),
        "voice_udp": child.get("ALLOW_VOICE_UDP", "yes"),
        "squid_version": ver.splitlines()[0] if ver else "?",
        "squid_running": running,
        "unknown": unknown,                  # checks that failed, and why (since 1.4.10)
        "squid_conf_managed": "Blighter Restrictor" in read(SQUID_CONF)[:600],
        "firewall_active": bool(sysst.get("firewall_active")),
        "firewall_rules": sysst.get("firewall_rules", "Firewall status unavailable"),
        "proxy_locked": bool(sysst.get("proxy_locked")),
        "child_is_admin": sysst.get("child_is_admin"),
        "other_admins": sysst.get("other_admins", []),
        "network_profile": sysst.get("network_profile", "?"),
        "control": read_control(),
        "bypassed": bool(sysst.get("off")),
        "home_net": home_net(),
        "warnings": sysst.get("warnings", []),
    })


def cmd_set():
    try:
        data = json.loads(sys.stdin.read(2_000_000))
    except ValueError:
        out({"ok": False, "message": "Input was not valid JSON"}, 1)
    mode = data.get("mode")
    if mode not in domains.MODES:
        out({"ok": False, "message": f"Unknown mode {mode!r}"}, 1)
    allow, n1, e1 = domains.clean_list([str(x) for x in data.get("allow", [])])
    block, n2, e2 = domains.clean_list([str(x) for x in data.get("block", [])])
    errors = [f"Allow list {e}" for e in e1] + [f"Block list {e}" for e in e2]
    if errors:
        out({"ok": False, "message": "Lists contain errors - nothing changed.", "errors": errors}, 1)

    # Back up the current files so we can roll back.
    os.makedirs(PREV_DIR, exist_ok=True)
    for p in MANAGED:
        dst = os.path.join(PREV_DIR, os.path.basename(p))
        if os.path.exists(p):
            shutil.copy2(p, dst)
        elif os.path.exists(dst):
            os.remove(dst)

    discord, home, opt_errors, opt_warnings = parse_options(data)
    if opt_errors:
        out({"ok": False, "message": "Settings contain errors - nothing changed.", "errors": opt_errors}, 1)
    opera = data.get("opera")
    opera = opera_blocked() if opera is None else bool(opera)
    discord_changed = discord != discord_allowed()
    home_changed = home != home_net()
    opera_changed = opera != opera_blocked()
    # The firewall's direct ports follow the mode under Filtered (since 1.4.1).
    mode_changed = mode != read_mode()

    write(ALLOW_FILE, "\n".join(allow) + "\n")
    write(BLOCK_FILE, "\n".join(block) + "\n")
    write(MODE_FILE, mode + "\n")
    write(RULES_FILE, render_rules(mode, allow, block, discord, home, opera))

    code, msg = squid_parse()
    ok = code == 0
    reload_msg = ""
    if ok:
        ok, reload_msg = squid_reload()
    if not ok:
        for p in MANAGED:
            src = os.path.join(PREV_DIR, os.path.basename(p))
            if os.path.exists(src):
                shutil.copy2(src, p)
        squid_reload()
        out({"ok": False,
             "message": "Squid rejected the new configuration - previous rules restored.",
             "errors": [parse_errors(msg + "\n" + reload_msg)]}, 1)

    message = "Applied and Squid reloaded."
    if discord_changed or home_changed or opera_changed:
        # Squid accepted the rules; now the settings (and the firewall) follow.
        save_conf({"ALLOW_VOICE_UDP": "yes" if discord else "no",
                   "HOME_NET_ALLOWED": "yes" if home["allowed"] else "no",
                   "HOME_NETS": " ".join(home["subnets"]),
                   "HOME_NET_NAME": home["name"],
                   "BLOCK_OPERA": "yes" if opera else "no"})
        if opera_changed:
            message += " Opera downloads " + ("blocked." if opera else "allowed.")
    if discord_changed or home_changed or mode_changed:
        fw_code, fw_msg = apply_firewall_options()
        if discord_changed:
            message += " Discord " + ("allowed." if discord else "blocked.")
        if home_changed:
            message += " Home network access " + ("on." if home["allowed"] else "off.")
        if fw_code != 0:
            message += " WARNING: the PC's firewall could not be updated: " + fw_msg[-300:]
    warn = [l for l in msg.splitlines() if "WARNING" in l] + opt_warnings
    out({"ok": True, "message": message, "discord": discord_allowed(), "home_net": home_net(),
         "opera": opera_blocked(),
         "control": read_control(),
         "notes": n1 + n2, "warnings": warn[-10:],
         "allow": allow, "block": block, "mode": mode})


def networks_from(entries):
    """entries: [(address, prefixlen, name)] -> [{"subnet", "name", "private", "address"}]."""
    nets, seen = [], set()
    for addr, plen, name in entries:
        try:
            iface = ipaddress.ip_interface(f"{addr}/{plen}")
        except ValueError:
            continue
        net = iface.network
        if net.is_loopback or net.is_link_local or str(net) in seen:
            continue
        seen.add(str(net))
        nets.append({"subnet": str(net), "name": name or "", "address": str(iface.ip),
                     "private": domains.is_private_net(net)})
    return nets


def current_networks():
    """The networks this PC is on now (adapters with a default route), with names."""
    code, text = system_ps1("netinfo")
    start = text.find("[")
    try:
        raw = json.loads(text[start:]) if code == 0 and start >= 0 else []
    except ValueError:
        raw = []
    if isinstance(raw, dict):
        raw = [raw]
    return networks_from([(e.get("address"), e.get("prefix"), e.get("name")) for e in raw])


def cmd_netinfo():
    out({"networks": current_networks()})


CONTROL_MESSAGES = {
    domains.CONTROL_FILTERED: "Filtered - the filters apply.",
    domains.CONTROL_BLOCK: "Block all - every website and Discord are blocked.",
    domains.CONTROL_OPEN: "Open all - everything is allowed (websites, games, apps, Discord); browsing is still recorded.",
}


def cmd_control(state, local):
    """The Controls tab's switch.  The browsers' proxy settings stay on in
    every state, so browsing is always recorded.  Squid's rules change, and
    the firewall follows ("options"): outgoing traffic allowed by default
    under Open all (since 1.4.1), blocked by default otherwise, Discord voice
    rule as the switch says.  Switches Blighter back on if it was switched
    off completely on the PC."""
    problems = []
    migrate_legacy()
    write_control(state, "pc" if local else "parent")
    write(RULES_FILE, render_rules(read_mode(), read(ALLOW_FILE).splitlines(), read(BLOCK_FILE).splitlines()))
    code, msg = squid_parse()
    ok, rmsg = (squid_reload() if code == 0 else (False, msg))
    if not ok:
        problems.append("Squid: " + parse_errors(rmsg))
    message = CONTROL_MESSAGES[state]
    if is_bypassed():
        code, msg = system_ps1("on", timeout=300)
        if code != 0:
            problems.append("Firewall / proxy: " + msg[-800:])
        else:
            message += "  Blighter had been switched off on the PC itself; it is back on."
    else:
        # Leaving Open all switches the other programs' allow rules off again,
        # which can take a minute or two on a PC with many Store apps.
        code, msg = apply_firewall_options(timeout=280)
        if code != 0:
            problems.append("Firewall: " + msg[-300:])
    out({"ok": not problems, "control": read_control(), "bypassed": is_bypassed(),
         "message": message, "errors": problems}, 0 if not problems else 1)


# ---- Log out / shut down / restart ----------------------------------------------
# Sessions are found with the Windows Terminal Services API (wtsapi32), which
# every edition has (quser.exe and msg.exe are missing on Windows Home).
WTS_USER_NAME = 5
WTS_DOMAIN_NAME = 7
WTS_SESSION_INFO_CLASS = 24      # WTSSessionInfo -> WTSINFOW (for the logon time)


def _sessions():
    """[(session id, "DOMAIN\\user")] for every session with a user signed in."""
    from ctypes import wintypes
    wts = ctypes.windll.wtsapi32

    class WTS_SESSION_INFO(ctypes.Structure):
        _fields_ = [("SessionId", wintypes.DWORD), ("pWinStationName", wintypes.LPWSTR),
                    ("State", ctypes.c_int)]

    ptr = ctypes.POINTER(WTS_SESSION_INFO)()
    count = wintypes.DWORD()
    if not wts.WTSEnumerateSessionsW(None, 0, 1, ctypes.byref(ptr), ctypes.byref(count)):
        raise OSError(ctypes.GetLastError(), "WTSEnumerateSessions failed")

    def query(sid, cls):
        buf, size = wintypes.LPWSTR(), wintypes.DWORD()
        if not wts.WTSQuerySessionInformationW(None, sid, cls, ctypes.byref(buf), ctypes.byref(size)):
            return ""
        try:
            return buf.value or ""
        finally:
            wts.WTSFreeMemory(buf)

    found = []
    try:
        for i in range(count.value):
            sid = ptr[i].SessionId
            user = query(sid, WTS_USER_NAME)
            if user:
                found.append((sid, query(sid, WTS_DOMAIN_NAME) + "\\" + user))
    finally:
        wts.WTSFreeMemory(ptr)
    return found


def _logon_time(session_id):
    """When a session was signed in to (Windows' own number for it), or "".
    With the session id it identifies one sign-in: ids are reused, times aren't."""
    from ctypes import wintypes

    class WTSINFOW(ctypes.Structure):
        _fields_ = [("State", ctypes.c_int), ("SessionId", wintypes.DWORD),
                    ("IncomingBytes", wintypes.DWORD), ("OutgoingBytes", wintypes.DWORD),
                    ("IncomingFrames", wintypes.DWORD), ("OutgoingFrames", wintypes.DWORD),
                    ("IncomingCompressedBytes", wintypes.DWORD), ("OutgoingCompressedBytes", wintypes.DWORD),
                    ("WinStationName", ctypes.c_wchar * 32), ("Domain", ctypes.c_wchar * 17),
                    ("UserName", ctypes.c_wchar * 21),
                    ("ConnectTime", ctypes.c_longlong), ("DisconnectTime", ctypes.c_longlong),
                    ("LastInputTime", ctypes.c_longlong), ("LogonTime", ctypes.c_longlong),
                    ("CurrentTime", ctypes.c_longlong)]

    wts = ctypes.windll.wtsapi32
    buf, size = ctypes.c_void_p(), wintypes.DWORD()
    if not wts.WTSQuerySessionInformationW(None, session_id, WTS_SESSION_INFO_CLASS, ctypes.byref(buf),
                                           ctypes.byref(size)):
        return ""
    try:
        if size.value < ctypes.sizeof(WTSINFOW):
            return ""
        return str(ctypes.cast(buf, ctypes.POINTER(WTSINFOW)).contents.LogonTime)
    finally:
        wts.WTSFreeMemory(buf)


def _account_sid(name):
    """DOMAIN\\user -> "S-1-5-..." (or "" if it cannot be looked up)."""
    from ctypes import wintypes
    adv = ctypes.windll.advapi32
    sid = ctypes.create_string_buffer(256)
    sid_len, dom_len = wintypes.DWORD(256), wintypes.DWORD(256)
    dom = ctypes.create_unicode_buffer(256)
    use = wintypes.DWORD()
    if not adv.LookupAccountNameW(None, name, sid, ctypes.byref(sid_len), dom, ctypes.byref(dom_len),
                                  ctypes.byref(use)):
        return ""
    text = wintypes.LPWSTR()
    if not adv.ConvertSidToStringSidW(sid, ctypes.byref(text)):
        return ""
    try:
        return text.value or ""
    finally:
        ctypes.windll.kernel32.LocalFree(text)


def cmd_logout():
    """Log the child's account out of every session it has on this PC."""
    conf = child_conf()
    user, want_sid = conf.get("CHILD_USER", ""), conf.get("CHILD_SID", "")
    if not user:
        out({"ok": False, "message": "No child account is recorded on this PC."}, 1)
    try:
        ids = [sid for sid, name in _sessions()
               if name.split("\\")[-1].lower() == user.lower()
               or (want_sid and _account_sid(name) == want_sid)]
    except OSError as e:
        out({"ok": False, "message": f"Could not list the PC's sessions: {e}"}, 1)
    if not ids:
        out({"ok": True, "logged_out": False, "message": f"{user} is not logged in."})
    failed = [i for i in ids if not ctypes.windll.wtsapi32.WTSLogoffSession(None, i, False)]
    if failed:
        out({"ok": False, "message": f"Could not log {user} out (Windows error {ctypes.GetLastError()})."}, 1)
    out({"ok": True, "logged_out": True, "message": f"{user} has been logged out."})


def cmd_power(action):
    """Shut down or restart in 5 seconds, so this reply reaches the parent app
    first.  (A delay also makes Windows close programs without asking.)"""
    flag = "/s" if action == "shutdown" else "/r"
    code, text = run(["shutdown.exe", flag, "/t", "5", "/d", "p:0:0",
                      "/c", "Blighter Restrictor: requested by the parent app"])
    if code != 0:
        out({"ok": False, "message": f"Could not {'shut down' if action == 'shutdown' else 'restart'} "
                                     f"the PC: {text[-300:]}"}, 1)
    out({"ok": True, "message": ("The PC is shutting down." if action == "shutdown" else "The PC is restarting.")})


# ---- login times and warned actions (since 1.4.0) ---------------------------------
LG_INCLUDE_INDIRECT = 1
MAX_PREFERRED_LENGTH = 0xFFFFFFFF


def _net_user_name(user):
    """The local account name for the Net* functions ("PC\\name" -> "name")."""
    return user.split("\\")[-1]


def _admins_group_name():
    """The local Administrators group's name in this PC's language."""
    from ctypes import wintypes
    adv = ctypes.windll.advapi32
    sid = ctypes.c_void_p()
    if not adv.ConvertStringSidToSidW("S-1-5-32-544", ctypes.byref(sid)):
        return None
    try:
        name, dom = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
        n, d, use = wintypes.DWORD(256), wintypes.DWORD(256), wintypes.DWORD()
        if not adv.LookupAccountSidW(None, sid, name, ctypes.byref(n), dom, ctypes.byref(d), ctypes.byref(use)):
            return None
        return name.value
    finally:
        ctypes.windll.kernel32.LocalFree(sid)


def _is_admin(user):
    """True / False, or None if it cannot be checked (directly or through a group)."""
    from ctypes import wintypes
    net = ctypes.windll.netapi32
    admins = _admins_group_name()
    if not admins:
        return None
    buf = ctypes.c_void_p()
    read_n, total = wintypes.DWORD(), wintypes.DWORD()
    rc = net.NetUserGetLocalGroups(None, _net_user_name(user), 0, LG_INCLUDE_INDIRECT, ctypes.byref(buf),
                                   ctypes.c_uint32(MAX_PREFERRED_LENGTH), ctypes.byref(read_n), ctypes.byref(total))
    if rc != 0:
        return None
    try:
        names = ctypes.cast(buf, ctypes.POINTER(wintypes.LPWSTR))
        groups = [names[i] for i in range(read_n.value)]
    finally:
        net.NetApiBufferFree(buf)
    return admins.lower() in (g.lower() for g in groups if g)


class _UserInfo1020(ctypes.Structure):
    _fields_ = [("units_per_week", ctypes.c_uint32), ("logon_hours", ctypes.POINTER(ctypes.c_ubyte))]


class _UserInfo11(ctypes.Structure):
    """USER_INFO_11 (NetUserGetInfo level 11), for its logon hours."""
    _fields_ = [("name", ctypes.c_wchar_p), ("comment", ctypes.c_wchar_p), ("usr_comment", ctypes.c_wchar_p),
                ("full_name", ctypes.c_wchar_p), ("priv", ctypes.c_uint32), ("auth_flags", ctypes.c_uint32),
                ("password_age", ctypes.c_uint32), ("home_dir", ctypes.c_wchar_p), ("parms", ctypes.c_wchar_p),
                ("last_logon", ctypes.c_uint32), ("last_logoff", ctypes.c_uint32),
                ("bad_pw_count", ctypes.c_uint32), ("num_logons", ctypes.c_uint32),
                ("logon_server", ctypes.c_wchar_p), ("country_code", ctypes.c_uint32),
                ("workstations", ctypes.c_wchar_p), ("max_storage", ctypes.c_uint32),
                ("units_per_week", ctypes.c_uint32), ("logon_hours", ctypes.POINTER(ctypes.c_ubyte)),
                ("code_page", ctypes.c_uint32)]


def _logon_hours(user):
    """The account's 21-byte logon hours (bytes), b"" for "all", or (None, error) if unreadable."""
    net = ctypes.windll.netapi32
    buf = ctypes.POINTER(_UserInfo11)()
    rc = net.NetUserGetInfo(None, _net_user_name(user), 11, ctypes.byref(buf))
    if rc != 0:
        return None, rc
    try:
        info = buf.contents
        if not info.logon_hours:
            return b"", 0
        hours = bytes(info.logon_hours[i] for i in range(21))
        return (b"" if hours == b"\xff" * 21 else hours), 0
    finally:
        net.NetApiBufferFree(buf)


def _set_logon_hours(user, hours):
    """hours: 21 bytes (b"\\x00" * 21 = never)."""
    net = ctypes.windll.netapi32
    arr = (ctypes.c_ubyte * 21)(*hours)
    info = _UserInfo1020(168, ctypes.cast(arr, ctypes.POINTER(ctypes.c_ubyte)))
    err = ctypes.c_uint32()
    rc = net.NetUserSetInfo(None, _net_user_name(user), 1020, ctypes.byref(info), ctypes.byref(err))
    return rc == 0, ("" if rc == 0 else f"Windows error {rc}")


def _lockable(user):
    return bool(user) and _net_user_name(user).lower() not in (ADMIN_USER, "administrator")


def _child_sessions():
    conf = child_conf()
    user, want_sid = conf.get("CHILD_USER", ""), conf.get("CHILD_SID", "")
    if not user:
        return []
    try:
        return [(sid, name) for sid, name in _sessions()
                if name.split("\\")[-1].lower() == user.lower()
                or (want_sid and _account_sid(name) == want_sid)]
    except OSError:
        return []


def _ps_quote(text):
    return "'" + text.replace("'", "''") + "'"


W32TIME_KEY = r"HKLM\SYSTEM\CurrentControlSet\Services\W32Time"
W32TIME_PARAMS = W32TIME_KEY + r"\Parameters"


def _w32time_state():
    """{"type": "NTP"/"NoSync"/..., "start": 2 auto / 3 manual / 4 disabled, "auto": bool or None}"""
    st = {"type": None, "start": None, "auto": None}
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\W32Time") as k:
            st["start"] = int(winreg.QueryValueEx(k, "Start")[0])
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\W32Time\Parameters") as k:
            st["type"] = str(winreg.QueryValueEx(k, "Type")[0])
    except (OSError, ValueError, ImportError):
        return st
    st["auto"] = st["type"] != "NoSync" and st["start"] != 4
    return st


def _run_steps(steps):
    for cmd in steps:
        code, text = run(cmd, timeout=45)
        # sc start: 1056 = already running
        if code != 0 and not (cmd[:2] == ["sc.exe", "start"] and "1056" in text):
            return False, f"{' '.join(cmd[:3])}: {text[-200:]}"
    return True, ""


class WindowsPC:
    state_dir = LOGIN_DIR

    def child_user(self):
        return child_conf().get("CHILD_USER", "")

    def child_is_admin(self):
        user = self.child_user()
        if not _lockable(user):
            return None
        try:
            return _is_admin(user)
        except (OSError, AttributeError, ctypes.ArgumentError):
            return None

    def set_locked(self, locked):
        user = self.child_user()
        if not _lockable(user):
            return False, f"'{user}' is not an account Blighter may lock."
        current, rc = _logon_hours(user)
        if current is None:
            return False, f"Could not read the account '{user}' (Windows error {rc})."
        never = b"\x00" * 21
        if locked:
            if current == never:
                return True, "already locked"
            os.makedirs(LOGIN_DIR, exist_ok=True)
            with open(PREV_HOURS, "w") as f:
                f.write(current.hex() + "\n")
            return _set_logon_hours(user, never)
        if current != never:
            return True, "not locked"
        try:
            prev = bytes.fromhex(read(PREV_HOURS).strip())
        except ValueError:
            prev = b""
        if len(prev) != 21 or prev == never:
            prev = b"\xff" * 21
        return _set_logon_hours(user, prev)

    def child_logged_in(self):
        return bool(_child_sessions())

    def logout(self):
        ids = [i for i, _ in _child_sessions()]
        failed = [i for i in ids if not ctypes.windll.wtsapi32.WTSLogoffSession(None, i, False)]
        return not failed, ("" if not failed else f"Windows error {ctypes.GetLastError()}")

    # for delayed actions (since 1.4.3): elapsed time, this boot, the child's sign-ins
    def uptime(self):
        k = ctypes.windll.kernel32
        k.GetTickCount64.restype = ctypes.c_ulonglong
        return k.GetTickCount64() / 1000.0     # since start, counting sleep; clock changes don't matter

    def boot_id(self):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager"
                                r"\Memory Management\PrefetchParameters") as k:
                return str(winreg.QueryValueEx(k, "BootId")[0])
        except OSError:
            return ""                          # then only the uptime counter shows a restart

    def child_sessions(self):
        return [f"{sid}@{_logon_time(sid)}" for sid, _ in _child_sessions()]

    def power(self, action):
        code, text = run(["shutdown.exe", "/s" if action == "shutdown" else "/r", "/t", "5", "/d", "p:0:0",
                          "/c", "Blighter Restrictor: login time is over" if action == "shutdown"
                          else "Blighter Restrictor: requested by the parent app"])
        return code == 0, text

    def notify(self, title, text):
        """A message box in each of the child's sessions, started there by a
        one-off scheduled task (works on Windows Home too; best effort)."""
        import base64
        sessions = _child_sessions()
        if not sessions or not os.path.exists(WARNING_PY) or not os.path.exists(PYTHONW):
            self.log("warning not shown: " + ("the child is not signed in" if not sessions
                                              else "blighter-warning.py or pythonw.exe is missing"))
            return
        enc = base64.b64encode(text.encode("utf-8")).decode("ascii")
        ps = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell",
                          "v1.0", "powershell.exe")
        arg = f'-I -X utf8 "{WARNING_PY}" {enc}'
        name = f"Warning {int(time.time())}"
        lines = [
            "$ErrorActionPreference = 'Stop'",
            f"$tp = {_ps_quote(TASK_PATH)}",
            # Old warnings that are no longer showing are tidied away.
            "Get-ScheduledTask -TaskPath $tp -ErrorAction SilentlyContinue | "
            "Where-Object { $_.TaskName -like 'Warning *' -and $_.State -ne 'Running' } | "
            "Unregister-ScheduledTask -Confirm:$false -ErrorAction SilentlyContinue",
            f"$a = New-ScheduledTaskAction -Execute {_ps_quote(PYTHONW)} -Argument {_ps_quote(arg)}",
            "$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
            "-ExecutionTimeLimit (New-TimeSpan -Minutes 30)",
        ]
        for i, (_, account) in enumerate(sorted(set(sessions))):
            n = f"{name} {i}"
            lines += [
                f"$p = New-ScheduledTaskPrincipal -UserId {_ps_quote(account)} -LogonType Interactive -RunLevel Limited",
                f"Register-ScheduledTask -TaskName {_ps_quote(n)} -TaskPath $tp -Action $a -Principal $p "
                "-Settings $s -Description 'Blighter Restrictor: a warning for the child' -Force | Out-Null",
                f"Start-ScheduledTask -TaskPath $tp -TaskName {_ps_quote(n)}",
            ]
        script = os.path.join(LOGIN_DIR, "show-warning.ps1")
        os.makedirs(LOGIN_DIR, exist_ok=True)
        with open(script, "w", encoding="utf-8-sig") as f:
            f.write("\r\n".join(lines) + "\r\n")
        code, out_text = run([ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                              "-File", script], timeout=60)
        if code != 0:
            self.log("warning not shown: " + out_text[-300:])
        else:
            self.log("warning box started for " + ", ".join(f"{acc} (session {sid})" for sid, acc in sorted(set(sessions))))

    # the clock (since 1.4.6; see lockout.py).  Windows' "Set time
    # automatically" is the Windows Time service's Type (NTP / NT5DS /
    # AllSync = on, NoSync = off) plus the service not being disabled.
    def time_info(self):
        code, tz = run(["tzutil.exe", "/g"], timeout=20)
        st = _w32time_state()
        return {"tz": tz.strip() if code == 0 else "", "auto": st["auto"]}

    def auto_state(self):
        return _w32time_state()

    def set_auto_on(self):
        st = _w32time_state()
        steps = []
        if st["start"] == 4:                                    # disabled
            steps.append(["sc.exe", "config", "w32time", "start=", "demand"])
        if st["type"] == "NoSync" or not st["type"]:
            steps.append(["reg.exe", "add", W32TIME_PARAMS, "/v", "Type", "/t", "REG_SZ", "/d", "NTP", "/f"])
        steps.append(["sc.exe", "start", "w32time"])
        steps.append(["w32tm.exe", "/config", "/update"])
        return _run_steps(steps)

    def restore_auto(self, saved):
        if not saved or saved.get("type") is None:
            return True, "nothing to put back"
        steps = [["reg.exe", "add", W32TIME_PARAMS, "/v", "Type", "/t", "REG_SZ", "/d", saved["type"], "/f"]]
        start = {2: "auto", 3: "demand", 4: "disabled"}.get(saved.get("start"))
        if start:
            steps.append(["sc.exe", "config", "w32time", "start=", start])
        steps.append(["w32tm.exe", "/config", "/update"])
        if saved.get("start") == 4:
            steps.append(["sc.exe", "stop", "w32time"])
        return _run_steps(steps)

    def align_timezone(self, cfg):
        want = cfg.get("tz_win") or ""
        if not want:
            return True, ""
        code, cur = run(["tzutil.exe", "/g"], timeout=20)
        cur = cur.strip()
        if code == 0 and cur == want:
            return True, ""
        code, text = run(["tzutil.exe", "/s", want], timeout=20)
        if code != 0:
            return False, f"could not set the time zone to {want}: {text[-200:]}"
        return True, f"time zone set to {want} (was {cur or 'unknown'})"

    def resync(self):
        run(["sc.exe", "start", "w32time"], timeout=30)          # "already running" is fine
        code, text = run(["w32tm.exe", "/resync", "/force"], timeout=45)
        return code == 0, ("" if code == 0 else text[-300:])

    def server_offset(self):
        # since 1.4.8: how far out the clock is, straight from the time server
        # this OS uses by default (for the log and the parent app; changes nothing)
        return lockout.sntp_offset("time.windows.com")

    def set_clock(self, ts):
        ms = int(float(ts) * 1000)
        code, text = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                          f"Set-Date -Date ([DateTimeOffset]::FromUnixTimeMilliseconds({ms}).LocalDateTime)"
                          " | Out-Null"], timeout=60)
        return code == 0, text[-300:]

    def bypassed(self):
        return is_bypassed()

    def log(self, text):
        try:
            os.makedirs(LOGIN_DIR, exist_ok=True)
            path = os.path.join(LOGIN_DIR, "log.txt")
            lines = read(path).splitlines()[-199:]
            lines.append(time.strftime("%Y-%m-%d %H:%M:%S ") + text)
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        except OSError:
            pass


def engine():
    return lockout.Engine(WindowsPC())


def kick_tick():
    """Run the minute check now (in the background) so a change takes effect at once."""
    run(["schtasks.exe", "/Run", "/TN", LOGIN_TASK], timeout=30)


def cmd_login_set():
    try:
        data = json.loads(sys.stdin.read(200_000))
    except ValueError:
        out({"ok": False, "message": "Input was not valid JSON"}, 1)
    ok, msg = engine().set_schedule(data)
    if ok:
        kick_tick()
        time.sleep(2)
    out({"ok": ok, "message": msg, "login": engine().describe()}, 0 if ok else 1)


def cmd_extend(arg):
    ok, msg = engine().set_extension("" if arg == "end" else arg)
    if ok:
        kick_tick()
        time.sleep(2)
    out({"ok": ok, "message": msg, "login": engine().describe()}, 0 if ok else 1)


def cmd_action(action, warn):
    eng = engine()
    if action == "cancel":
        ok, msg = eng.cancel_pending()
    elif warn == 0:
        if eng.pending():
            eng.cancel_pending()
        if action == "logout":
            cmd_logout()
        cmd_power(action)
    else:
        ok, msg = eng.set_pending(action, warn)
        kick_tick()
    out({"ok": ok, "message": msg, "login": eng.describe()}, 0 if ok else 1)


def cmd_tick():
    if not os.path.exists(CHILD_CONF):
        return
    try:
        engine().tick()               # login times first: nothing below may delay them
    finally:
        for e in run_hooks(TICK_HOOKS):
            print(e, file=sys.stderr)


def cmd_clock_align(arg):
    """The parent's "Keep child system clock aligned with mine" (since 1.4.6)."""
    data = {}
    if arg == "on":
        try:
            data = json.loads(sys.stdin.read(10_000) or "{}")
        except ValueError:
            out({"ok": False, "message": "Input was not valid JSON"}, 1)
        if not isinstance(data, dict):
            out({"ok": False, "message": "Input was not in the expected form"}, 1)
    eng = engine()
    ok, msg = eng.set_clock_align(arg == "on", str(data.get("tz", "")), str(data.get("tz_win", "")))
    out({"ok": ok, "message": msg, "login": eng.describe()}, 0 if ok else 1)


def cmd_clock_set(arg):
    """Set the clock to the parent's (only while kept aligned; since 1.4.6)."""
    try:
        ts = float(arg)
    except ValueError:
        out({"ok": False, "message": "Not a time"}, 1)
    if not 1.7e9 < ts < 4.1e9:
        out({"ok": False, "message": "That time is not plausible"}, 1)
    eng = engine()
    ok, msg = eng.clock_set(ts)
    out({"ok": ok, "message": msg, "login": eng.describe()}, 0 if ok else 1)


def cmd_release():
    ok, msg = engine().release()
    for name in (lockout.PENDING_FILE, lockout.EXTENSION_FILE):
        try:
            os.remove(os.path.join(LOGIN_DIR, name))
        except FileNotFoundError:
            pass
    errors = run_hooks(RELEASE_HOOKS)
    if errors:
        ok, msg = False, "; ".join([msg] + errors)
    out({"ok": ok, "message": msg}, 0 if ok else 1)


def cmd_reload():
    # Rewrite rules.conf too, so a PC set up by an older version gets the
    # current Squid settings (e.g. the neutral error pages).
    migrate_legacy()
    write(RULES_FILE, render_rules(read_mode(), read(ALLOW_FILE).splitlines(), read(BLOCK_FILE).splitlines()))
    code, msg = squid_parse()
    if code != 0:
        out({"ok": False, "message": "Squid configuration check failed",
             "errors": [parse_errors(msg)]}, 1)
    ok, msg = squid_reload()
    out({"ok": ok, "message": "Squid reloaded." if ok else "Reload failed",
         "errors": [] if ok else [msg]}, 0 if ok else 1)


def cmd_log(args):
    try:
        n = max(1, min(int(args[0]) if args else 2000, MAX_LOG_LINES))
    except ValueError:
        sys.exit("log: N must be a number")
    rotated = len(args) > 1 and args[1] == "rotated"
    files = [os.path.join(LOG_DIR, "access.log")]
    if rotated:   # Squid's own rotation: access.log.0 is the newest old log
        files += [os.path.join(LOG_DIR, f"access.log.{i}") for i in range(0, 15)]
    collected = []
    for p in files:  # newest first
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except (FileNotFoundError, PermissionError):
            continue
        collected = lines + collected
        if len(collected) >= n:
            break
    sys.stdout.write("\n".join(collected[-n:]) + "\n")


def _rotated_logs():
    """Squid's own rotation on Windows: access.log.0 is the newest old log."""
    return [p for p in (os.path.join(LOG_DIR, f"access.log.{i}") for i in range(0, 15)) if os.path.exists(p)]


def cmd_logstart(args):
    try:
        n = max(1, min(int(args[0]), MAX_LOG_LINES))
    except (ValueError, IndexError):
        sys.exit("logstart: N must be a number")
    rotated = len(args) > 1 and args[1] == "rotated"
    res = logtail.start(os.path.join(LOG_DIR, "access.log"), _rotated_logs(), n, rotated)
    res["bypassed"] = is_bypassed()
    res["control"] = read_control()
    out(res)


def cmd_lognext(args):
    if len(args) != 2 or not args[1].isdigit():
        sys.exit("lognext: INO OFFSET")
    ino = "" if args[0] == "-" else args[0]
    res = logtail.next_lines(os.path.join(LOG_DIR, "access.log"), _rotated_logs(), ino, args[1])
    res["bypassed"] = is_bypassed()
    res["control"] = read_control()
    out(res)


def cmd_init():
    os.makedirs(BASE, exist_ok=True)
    if not os.path.exists(ALLOW_FILE):
        write(ALLOW_FILE, DEFAULT_ALLOW)
    if not os.path.exists(BLOCK_FILE):
        write(BLOCK_FILE, DEFAULT_BLOCK)
    if not os.path.exists(MODE_FILE):
        write(MODE_FILE, domains.MODE_BLOCKLIST + "\n")
    migrate_legacy()
    if not os.path.exists(DNS_FILE):
        write(DNS_FILE, "dns_nameservers 1.1.1.1 8.8.8.8\n")
    allow = read(ALLOW_FILE).splitlines()
    block = read(BLOCK_FILE).splitlines()
    write(RULES_FILE, render_rules(read_mode(), allow, block))
    errors = run_hooks(INIT_HOOKS)
    if errors:
        sys.exit("\n".join(errors))
    print("Blighter rule files ready in " + BASE)


# ---- SSH pre-login banner for the parent app's "Find PCs" (since 1.4.0) --------
BANNER_FILE = os.path.join(HERE, "ssh-banner")


def os_name():
    """'Windows 11 Home' (Windows 11 still calls itself 'Windows 10' in ProductName)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as k:
            name = str(winreg.QueryValueEx(k, "ProductName")[0])
            build = int(winreg.QueryValueEx(k, "CurrentBuildNumber")[0])
    except (OSError, ValueError, ImportError):
        return "Windows"
    name = name.replace("Microsoft ", "")
    if build >= 22000:
        name = name.replace("Windows 10", "Windows 11")
    return name


def _banner_part(text):
    """One printable part of the banner (no separator dots, at most 64 characters)."""
    return "".join(c for c in text if c.isprintable() and c != "\u00b7").strip()[:64]


def banner_text():
    host = _banner_part(socket.gethostname().split(".")[0]) or "PC"
    system = _banner_part(os_name()) or "Windows"
    return f"Blighter child {VERSION} \u00b7 {host} \u00b7 {system}\n"


def cmd_banner():
    text = banner_text()
    if read(BANNER_FILE) != text:
        write(BANNER_FILE, text)
    out({"ok": True, "message": "SSH banner: " + text.strip()})


USAGE = ("usage: blighter-apply get|status|set|reload|log N [rotated]|logstart N [rotated]|"
         "lognext INO OFFSET|init|netinfo|filtered|block|open [local]|logout|shutdown|restart|"
         "action logout|restart|shutdown 0|5|15|action cancel|login-set|extend HH:MM|end|tick|release|banner|"
         "clock-align on|off|clock-set TIME")


def main():
    args = sys.argv[1:]
    if not args:
        sys.exit(USAGE)
    if not is_elevated():
        out({"ok": False, "message":
             "This helper needs full administrator rights.  Run it from a PowerShell or "
             "Terminal window opened with 'Run as administrator' (the title starts with "
             "'Administrator:').  If the parent app reports this, the 'blighter' account is "
             "not an administrator: run 'Install Blighter Child.cmd' on the PC again."}, 3)
    cmd, rest = args[0], args[1:]
    if cmd == "get" and not rest:
        cmd_get()
    elif cmd == "status" and not rest:
        cmd_status()
    elif cmd == "set" and not rest:
        cmd_set()
    elif cmd == "reload" and not rest:
        cmd_reload()
    elif cmd == "log" and len(rest) <= 2:
        cmd_log(rest)
    elif cmd == "logstart" and 1 <= len(rest) <= 2:
        cmd_logstart(rest)
    elif cmd == "lognext" and len(rest) == 2:
        cmd_lognext(rest)
    elif cmd == "init" and not rest:
        cmd_init()
    elif cmd == "netinfo" and not rest:
        cmd_netinfo()
    elif cmd in domains.CONTROLS and rest in ([], ["local"]):
        cmd_control(cmd, bool(rest))
    elif cmd == "logout" and not rest:
        cmd_logout()
    elif cmd in ("shutdown", "restart") and not rest:
        cmd_power(cmd)
    elif cmd == "action" and rest == ["cancel"]:
        cmd_action("cancel", 0)
    elif cmd == "action" and len(rest) == 2 and rest[0] in lockout.ACTIONS and rest[1] in ("0", "5", "15"):
        cmd_action(rest[0], int(rest[1]))
    elif cmd == "login-set" and not rest:
        cmd_login_set()
    elif cmd == "extend" and len(rest) == 1 and (rest[0] == "end" or lockout.parse_hhmm(rest[0]) is not None):
        cmd_extend(rest[0])
    elif cmd == "tick" and not rest:
        cmd_tick()
    elif cmd == "clock-align" and rest in (["on"], ["off"]):
        cmd_clock_align(rest[0])
    elif cmd == "clock-set" and len(rest) == 1:
        cmd_clock_set(rest[0])
    elif cmd == "release" and not rest:
        cmd_release()
    elif cmd == "banner" and not rest:
        cmd_banner()
    elif cmd in EXTRA_COMMANDS:
        EXTRA_COMMANDS[cmd](rest)
    else:
        sys.exit(USAGE)


if __name__ == "__main__":
    main()
