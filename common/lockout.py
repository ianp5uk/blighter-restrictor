# -----------------------------------------------------------------------------
# Blighter Restrictor - login times, warnings and delayed actions (since 1.4.0).
#
# Purpose: the rules behind the Controls tab's "Login times" and the warned
# Log out / Restart / Shut down buttons, shared by the parent app (checking
# and drawing a schedule) and both PC helpers (enforcing it), so all three
# agree exactly.  Nothing here touches the operating system directly: the
# helpers pass in a small "platform" object (see Engine) that knows how to
# lock the child's account, see whether the child is logged in, log them
# out, switch the PC off and show a warning on the child's screen.
#
# The schedule (schedule.json on the PC):
#   {"enabled": true,
#    "days": [[["07:00", "08:15"], ["15:30", "21:00"]], ...],   7 lists, Monday first;
#            each day has 0, 1 or 2 allowed periods "HH:MM" to "HH:MM"
#            (any minute since 1.4.3 - 5-minute steps before; "00:00" is only a
#            start and "24:00" only an end; no period past midnight)
#    "warn": 15 | 5 | 0,          minutes of warning before the lock
#                                 (15 = at 15, 5 and 1; 5 = at 5 and 1 - the
#                                 1-minute warning since 1.4.3)
#    "at_lock": "logout" | "shutdown"}
#   Outside the allowed periods the child's account is locked (no new logins);
#   a day with no periods is locked all day.  enabled false = no limit.
# Extra time ("Allow until [time] today", extension.json): {"until": "YYYY-MM-DD HH:MM"}.
#   Until then the child may log in whatever the schedule says.  It expires by itself.
# A delayed action (pending.json, since 1.4.3):
#   {"action", "warn", "sent", "created", "boot", "up_created", "up_at", "sessions"}.
#   One at a time; a new one replaces it.  Warnings as for the lock.  It
#   counts ELAPSED time on the PC's uptime counter ("up_at"), so correcting
#   the PC's clock never makes it early or late.  It belongs to this boot
#   and to the child's sign-in(s) at the time ("sessions"): after a restart,
#   a power cut, or the child signing out (or out and in again) it is
#   dropped.  A shutdown or restart set while the child was not signed in
#   belongs to the boot only.  (Before 1.4.3 it kept a clock time, "at".)
# lock state (lockstate.json): {"locked", "grace_until", "sent"} - whether THIS
#   program locked the account (it never unlocks one it did not lock), and the
#   warnings already shown; "announced" = the lock moment the warnings were
#   for (since 1.4.3 the lock moment itself, not the time after the warning
#   box appeared - which on Windows is seconds later and made the warnings
#   start again and the lockout come late).
# Warnings (since 1.4.8): each is shown at its point (within WARN_SLACK
# seconds, not up to 30 s early) and gives the minutes left rounded, not
# rounded up ("5 minutes", not 6); it is recorded as shown BEFORE the box
# opens, so a minute check running at the same moment in another process
# can't show it a second time.
#
# Safety rules (Engine.tick):
#   * only the recorded child account is ever locked, never an administrator
#     (if the child's account is an administrator the schedule is not enforced)
#   * a child who is logged in is never locked out without the chosen
#     warnings: if lock time arrives unannounced (the schedule was just
#     applied, or the PC was asleep) the warnings start then
#   * an unreadable schedule means "no limit", never "locked"
#   * login times follow the PC's clock (they have to); the parent app
#     compares the PC's local time with its own ("clock" and "time" in
#     describe()) and warns if they differ by more than 2 minutes, if the
#     time zones differ, or if automatic time setting is off
#
# The PC's clock (since 1.4.6, Engine.clock_check, run by every tick):
#   at start (every minute for the first 10 minutes, until a sync works -
#   the network is often not up yet) and then hourly:
#   * "Keep child system clock aligned" off (no clock.json): if the PC sets
#     its time automatically, ask it to sync now.  No setting is changed.
#   * on (clock.json {"align": true, "tz", "tz_win", "saved"}, written when
#     the parent ticks it): switch automatic time setting on and put the
#     parent's time zone back if either was changed, then sync.  "saved" is
#     the PC's own automatic/manual setting from before the tick; unticking
#     puts exactly that back (manual stays manual, automatic stays
#     automatic) and deletes clock.json.  The time and time zone stay as
#     corrected.
#   The parent app may also set the clock to its own (clock_set) when it
#   finds it more than 2 minutes out while the box is ticked - that works
#   without the internet.  The last result is in clockrun.json and the log.
#   Since 1.4.8 each check (and each clock_set) also asks the internet time
#   server how far out this PC's clock is (platform server_offset(), an SNTP
#   query) and records it in clockrun.json, so the log tells the truth when
#   a sync "succeeds" but the clock is still out (Windows won't make a large
#   correction itself), and the parent app can tell whether its OWN clock is
#   the wrong one.
#
# Copyright (C) 2026 Ian Packer
# SPDX-License-Identifier: GPL-3.0-or-later
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the Free
# Software Foundation, either version 3 of the License, or (at your option)
# any later version.  It is distributed WITHOUT ANY WARRANTY; see the
# LICENSE file or <https://www.gnu.org/licenses/> for details.
# -----------------------------------------------------------------------------

import datetime as dt
import json
import math
import os
import socket
import struct
import time

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
STEP = 1                      # minutes (any minute since 1.4.3)
MAX_PERIODS = 2
WARN_CHOICES = (15, 5, 0)     # 15 = warnings at 15, 5 and 1 minutes; 5 = at 5 and 1; 0 = none
AT_LOCK = ("logout", "shutdown")
ACTIONS = ("logout", "restart", "shutdown")
ACTION_WORDS = {"logout": "log you out", "restart": "restart", "shutdown": "shut down"}
ACTION_NOUNS = {"logout": "log out", "restart": "restart", "shutdown": "shut down"}

SCHEDULE_FILE = "schedule.json"
EXTENSION_FILE = "extension.json"
PENDING_FILE = "pending.json"
LOCKSTATE_FILE = "lockstate.json"
CLOCK_FILE = "clock.json"     # the parent's "keep the clock aligned" setting (since 1.4.6)
CLOCKRUN_FILE = "clockrun.json"  # when the clock was last checked, and how it went
CLOCK_BOOT_WINDOW = 600       # seconds after start: retry the sync every minute until it works
CLOCK_EVERY = 3600            # seconds: then hourly
ANNOUNCE_SLACK = 60           # seconds: a lock moment within this of "announced" was warned for
WARN_SLACK = 3                # seconds: a warning point counts as reached this much early (1.4.8)
SERVER_LIMIT = 120            # seconds: the clock is "out" from the time server by more (1.4.8)
NTP_EPOCH = 2208988800        # seconds from 1900 (NTP) to 1970 (Unix)


def sntp_offset(host, timeout=5.0, now=time.time):
    """Seconds this PC's clock is ahead (+) or behind (-) the time server
    (one SNTP query, RFC 4330).  Raises OSError if there is no usable answer."""
    addr = socket.getaddrinfo(host, 123, 0, socket.SOCK_DGRAM)[0]
    with socket.socket(addr[0], socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        t1 = now()
        sock.sendto(b"\x23" + bytes(47), addr[4])            # version 4, client
        data = sock.recvfrom(512)[0]
        t4 = now()
    if len(data) < 48 or data[0] & 7 != 4 or data[1] == 0:
        raise OSError(f"{host} gave no usable time")
    def stamp(b):
        sec, frac = struct.unpack("!II", b)
        return sec - NTP_EPOCH + frac / 2 ** 32
    rx, tx = stamp(data[32:40]), stamp(data[40:48])
    return -((rx - t1) + (tx - t4)) / 2


def describe_offset(seconds):
    """'about 20 hours ahead of' and the like, for messages."""
    a = abs(seconds)
    if a < 5400:
        n, unit = max(1, round(a / 60)), "minute"
    elif a < 172800:
        n, unit = round(a / 3600), "hour"
    else:
        n, unit = round(a / 86400), "day"
    return f"about {n} {unit}{'s' if n != 1 else ''} {'ahead of' if seconds > 0 else 'behind'}"


def empty_schedule():
    return {"enabled": False, "days": [[] for _ in DAYS], "warn": 15, "at_lock": "logout"}


def _minutes(remaining):
    """Whole minutes for a warning's text (since 1.4.8 rounded, not rounded
    up: at the 5-minute point it says 5, not 6)."""
    return max(1, round(remaining / 60))


def thresholds(warn):
    """Warning points in seconds before the event."""
    return {15: [900, 300, 60], 5: [300, 60], 0: []}.get(warn, [])


# ---- times ----------------------------------------------------------------------
def parse_hhmm(text, allow_24=False):
    """"HH:MM" -> minutes since midnight, or None."""
    if not isinstance(text, str) or len(text) != 5 or text[2] != ":":
        return None
    h, m = text[:2], text[3:]
    if not (h.isdigit() and m.isdigit()):
        return None
    h, m = int(h), int(m)
    if m >= 60 or m % STEP:
        return None
    total = h * 60 + m
    if total > 24 * 60 or (total == 24 * 60 and not allow_24):
        return None
    return total


def hhmm(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def typed_time(text, end=False):
    """A time typed in the parent app -> ("HH:MM", "") or ("", why not).
    Accepts 9:05, 09:05 and 0905.  00:00 is only a start, 24:00 only an end
    (the end of the day)."""
    t = (text or "").strip()
    if t.isdigit() and len(t) in (3, 4):
        t = t[:-2] + ":" + t[-2:]
    h, sep, m = t.partition(":")
    if not (sep and h.isdigit() and m.isdigit() and 1 <= len(h) <= 2 and len(m) == 2):
        return "", "Type a time as HH:MM, e.g. 08:30."
    h, m = int(h), int(m)
    if m > 59 or h > 24 or (h == 24 and m):
        return "", "Hours 00-23 and minutes 00-59 (24:00 = the end of the day)."
    if end and h == 0 and m == 0:
        return "", "Use 24:00 for the end of the day (00:00 is the start)."
    if not end and h == 24:
        return "", "24:00 is the end of the day; the day starts at 00:00."
    return hhmm(h * 60 + m), ""


# ---- checking -------------------------------------------------------------------
def clean_schedule(data):
    """Validate a schedule from the parent app.  Returns (schedule, errors)."""
    errors = []
    if not isinstance(data, dict):
        return empty_schedule(), ["The schedule is not in the expected form."]
    days = data.get("days")
    if not isinstance(days, list) or len(days) != 7:
        return empty_schedule(), ["The schedule must have seven days."]
    clean_days = []
    for name, periods in zip(DAYS, days):
        if not isinstance(periods, list) or len(periods) > MAX_PERIODS:
            errors.append(f"{name}: at most {MAX_PERIODS} periods.")
            clean_days.append([])
            continue
        spans = []
        for p in periods:
            if not (isinstance(p, (list, tuple)) and len(p) == 2):
                errors.append(f"{name}: a period is not in the expected form.")
                continue
            a, b = parse_hhmm(p[0]), parse_hhmm(p[1], allow_24=True)
            if a is None or b is None:
                errors.append(f"{name}: {p[0]} to {p[1]} is not a valid time.")
                continue
            if b <= a:
                errors.append(f"{name}: {p[0]} to {p[1]} ends before it starts.  A period can't "
                              "run past midnight - add the rest to the next day, starting 00:00.")
                continue
            spans.append((a, b))
        spans.sort()
        if len(spans) == 2 and spans[1][0] < spans[0][1]:
            errors.append(f"{name}: the two periods overlap.")
        clean_days.append([[hhmm(a), hhmm(b)] for a, b in spans])
    warn = data.get("warn", 15)
    if warn not in WARN_CHOICES:
        errors.append("Unknown warning choice.")
        warn = 15
    at_lock = data.get("at_lock", "logout")
    if at_lock not in AT_LOCK:
        errors.append("Unknown choice for lock time.")
        at_lock = "logout"
    return ({"enabled": bool(data.get("enabled")), "days": clean_days, "warn": warn,
             "at_lock": at_lock}, errors)


def load_schedule(text):
    """Schedule from the file's text.  Anything unreadable = no limit (fail open)."""
    try:
        sched, errors = clean_schedule(json.loads(text))
    except (ValueError, TypeError):
        return empty_schedule()
    if errors:
        sched["enabled"] = False
    return sched


# ---- allowed time ------------------------------------------------------------------
def _day_spans(sched, day):
    """[(start datetime, end datetime)] of allowed periods on one date."""
    out = []
    base = dt.datetime.combine(day, dt.time())
    for a, b in sched["days"][day.weekday()]:
        out.append((base + dt.timedelta(minutes=parse_hhmm(a)),
                    base + dt.timedelta(minutes=parse_hhmm(b, True))))
    return out


def allowed_spans(sched, now, extension=None, days_ahead=8):
    """Merged allowed periods from yesterday to days_ahead days on (local, naive datetimes)."""
    spans = []
    start = now.date() - dt.timedelta(days=1)
    for i in range(days_ahead + 2):
        spans += _day_spans(sched, start + dt.timedelta(days=i))
    if extension and extension > now:
        spans.append((now.replace(second=0, microsecond=0), extension))
    spans.sort()
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def state_at(sched, now, extension=None):
    """{"limited", "allowed", "next_lock", "next_unlock"} (datetimes or None).
    next_lock: when the current allowed period ends; next_unlock: when the
    current locked time ends."""
    if not sched.get("enabled"):
        return {"limited": False, "allowed": True, "next_lock": None, "next_unlock": None}
    spans = allowed_spans(sched, now, extension)
    for a, b in spans:
        if a <= now < b:
            return {"limited": True, "allowed": True, "next_lock": b, "next_unlock": None}
    nxt = next((a for a, _ in spans if a > now), None)
    return {"limited": True, "allowed": False, "next_lock": None, "next_unlock": nxt}


def when_text(moment, now):
    """"21:00", "07:00 tomorrow" or "07:00 on Monday"."""
    if moment is None:
        return ""
    t = moment.strftime("%H:%M")
    if moment.date() == now.date():
        return t
    if moment.date() == now.date() + dt.timedelta(days=1):
        return t + " tomorrow"
    if moment.date() < now.date() + dt.timedelta(days=7):
        return f"{t} on {DAYS[moment.weekday()]}"
    return t + moment.strftime(" on %d %b")


def parse_extension(text, now):
    """extension.json text -> datetime it ends, or None if absent / over / unreadable."""
    try:
        until = dt.datetime.strptime(json.loads(text)["until"], "%Y-%m-%d %H:%M")
    except (ValueError, TypeError, KeyError):
        return None
    return until if until > now else None


def _zone_ok(name, allow_empty=False):
    """A time zone name as sent by the parent: "Europe/London", "GMT Standard Time"."""
    if not name:
        return allow_empty
    return len(name) <= 64 and all(c.isalnum() or c in " /_+-.()" for c in name)


def _auto_word(saved):
    a = (saved or {}).get("auto")
    return "automatic" if a else ("manual" if a is False else "as it was")


# ---- the PC side -------------------------------------------------------------------
class Engine:
    """Enforces the schedule and delayed actions on the PC.

    platform must provide:
      state_dir                  folder for the four files
      child_user()               the child's account name ("" if none)
      child_is_admin()           True / False / None (unknown)
      set_locked(locked)         (ok, message) - lock / unlock the child's account
      child_logged_in()          bool
      logout()                   (ok, message)
      power(action)              (ok, message) - "restart" / "shutdown"
      notify(title, text)        show a warning on the child's screen (best effort)
      bypassed()                 True if Blighter is switched off completely
      log(text)                  optional record
    and, for delayed actions (since 1.4.3; without them the PC's clock is used):
      uptime()                   seconds since the PC started, counting sleep,
                                 unaffected by clock changes
      boot_id()                  text that changes at every start ("" if unknown)
      child_sessions()           ids of the child's current sign-ins (each new
                                 sign-in gets a new id; locking the screen doesn't)
    and, for the clock (since 1.4.6; without them clock_check does nothing):
      time_info()                {"tz": zone name, "auto": True/False/None}
      auto_state()               the automatic/manual setting, to put back later (a dict)
      set_auto_on()              (ok, message) switch automatic time setting on
      restore_auto(saved)        (ok, message) put back what auto_state() returned
      align_timezone(cfg)        (ok, message) set the zone in clock.json; message ""
                                 if it was already right
      resync()                   (ok, message) sync with the time server now
      set_clock(ts)              (ok, message) set the clock to this Unix time
    """

    def __init__(self, platform, now=None, sleep=None):
        self.p = platform
        self.now = now or dt.datetime.now
        self.sleep = sleep or time.sleep

    # files
    def _path(self, name):
        return os.path.join(self.p.state_dir, name)

    def _read(self, name):
        try:
            with open(self._path(name), encoding="utf-8") as f:
                return f.read()
        except (FileNotFoundError, PermissionError):
            return ""

    def _write(self, name, obj):
        os.makedirs(self.p.state_dir, exist_ok=True)
        path = self._path(name)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        os.replace(tmp, path)

    def _remove(self, name):
        try:
            os.remove(self._path(name))
        except FileNotFoundError:
            pass

    def _json(self, name):
        try:
            v = json.loads(self._read(name) or "{}")
            return v if isinstance(v, dict) else {}
        except ValueError:
            return {}

    def schedule(self):
        text = self._read(SCHEDULE_FILE)
        return load_schedule(text) if text else empty_schedule()

    def extension(self, now):
        return parse_extension(self._read(EXTENSION_FILE), now)

    # the PC's own counters (see the class notes)
    def _uptime(self):
        f = getattr(self.p, "uptime", None)
        return f() if f else self.now().timestamp()

    def _boot(self):
        f = getattr(self.p, "boot_id", None)
        return (f() or "") if f else ""

    def _sessions(self):
        f = getattr(self.p, "child_sessions", None)
        try:
            return sorted(str(x) for x in f()) if f else []
        except OSError:
            return []

    def pending(self):
        """The delayed action, or None.  One that no longer belongs to this
        boot or to the child's sign-in is removed here (and logged)."""
        p = self._json(PENDING_FILE)
        if not p:
            return None
        why = ""
        if p.get("action") not in ACTIONS or not isinstance(p.get("up_at"), (int, float)):
            why = "not in the expected form (or from before 1.4.3)"
        else:
            boot = self._boot()
            if p.get("boot") and boot and p["boot"] != boot:
                why = "the PC has restarted since"
            elif self._uptime() < p.get("up_created", 0) - 5:
                why = "the PC has restarted since"
            elif p.get("sessions") and not set(p["sessions"]) & set(self._sessions()):
                why = "the child has signed out since"
        if why:
            self._remove(PENDING_FILE)
            self._log(f"delayed {p.get('action', 'action')} dropped: {why}")
            return None
        return p

    def _pending_left(self, pend):
        """Seconds until the delayed action (elapsed time, not the clock)."""
        return pend["up_at"] - self._uptime()

    def _log(self, text):
        log = getattr(self.p, "log", None)
        if log:
            log(text)

    # what the parent app sees
    def describe(self):
        now = self.now()
        sched = self.schedule()
        ext = self.extension(now)
        ls = self._json(LOCKSTATE_FILE)
        st = state_at(sched, now, ext)
        grace = ls.get("grace_until")
        if st["limited"] and not st["allowed"] and grace and grace > now.timestamp():
            st = dict(st, allowed=True, next_lock=dt.datetime.fromtimestamp(grace))
        admin = self.p.child_is_admin()
        pend = self.pending()
        info = {
            "schedule": sched,
            "extension": ext.strftime("%H:%M") if ext else "",
            "now": now.strftime("%Y-%m-%d %H:%M"),
            "clock": now.timestamp(),       # for the parent's clock check (since 1.4.3)
            "limited": st["limited"],
            "allowed": st["allowed"],
            "locked": bool(ls.get("locked")),
            "next_lock": when_text(st["next_lock"], now),
            "next_unlock": when_text(st["next_unlock"], now),
            "child_is_admin": admin,
            "enforced": st["limited"] and admin is False and not self.p.bypassed(),
            "pending": None,
            "time": self.time_describe(now),   # since 1.4.6
        }
        if pend:
            left = max(0, self._pending_left(pend))
            at = now + dt.timedelta(seconds=left)
            info["pending"] = {"action": pend["action"], "at": when_text(at, now),
                               "in_minutes": math.ceil(left / 60), "warn": pend.get("warn", 0)}
        return info

    # parent requests
    def set_schedule(self, data):
        sched, errors = clean_schedule(data)
        if errors:
            return False, "The login times were not changed: " + " ".join(errors)
        if sched["enabled"]:
            admin = self.p.child_is_admin()
            if admin:
                return False, ("The child's account is an administrator, so login times can't be "
                               "enforced - they could simply undo them.  Make it a standard account first.")
            if admin is None:
                return False, "The child's account could not be checked, so login times were not switched on."
        self._write(SCHEDULE_FILE, sched)
        if not sched["enabled"]:
            self._remove(EXTENSION_FILE)
        return True, ("Login times saved and in force." if sched["enabled"] else "Login times switched off.")

    def set_extension(self, until_hhmm):
        """"HH:MM" today, or "" to end extra time now."""
        now = self.now()
        if not until_hhmm:
            self._remove(EXTENSION_FILE)
            return True, "Extra time ended."
        if not self.schedule()["enabled"]:
            return False, "Login times are off, so there is no need for extra time."
        m = parse_hhmm(until_hhmm)
        if m is None:
            return False, f"{until_hhmm} is not a valid time."
        until = dt.datetime.combine(now.date(), dt.time()) + dt.timedelta(minutes=m)
        if until <= now:
            return False, f"{until_hhmm} has already passed today."
        self._write(EXTENSION_FILE, {"until": until.strftime("%Y-%m-%d %H:%M")})
        return True, f"Extra time: allowed until {until_hhmm} today."

    def set_pending(self, action, warn):
        """A warned action.  (Immediate ones are done by the helper directly.)"""
        if action not in ACTIONS or warn not in (5, 15):
            return False, "Unknown action."
        logged_in = self.p.child_logged_in()
        if action == "logout" and not logged_in:
            return True, f"{self.p.child_user()} is not logged in."
        up = self._uptime()
        pend = {"action": action, "warn": warn, "sent": [], "created": self.now().timestamp(),
                "boot": self._boot(), "up_created": up, "up_at": up + warn * 60,
                "sessions": self._sessions() if logged_in else []}
        self._write(PENDING_FILE, pend)
        self._log(f"delayed {action} set: in {warn} minutes, sessions {pend['sessions'] or 'none'}")
        self._warn_pending(pend)
        who = "" if logged_in else "  The child is not logged in now, so no warning was shown."
        return True, f"{ACTION_NOUNS[action].capitalize()} in {warn} minutes, after warnings.{who}"

    def cancel_pending(self):
        pend = self.pending()
        self._remove(PENDING_FILE)
        if not pend:
            return True, "Nothing was waiting."
        if pend.get("sent") and self.p.child_logged_in():
            self._notify(f"The planned {ACTION_NOUNS[pend['action']]} has been cancelled.")
        return True, f"The planned {ACTION_NOUNS[pend['action']]} was cancelled."

    def release(self):
        """Unlock the account if this program locked it (setup removal, switch-off)."""
        ls = self._json(LOCKSTATE_FILE)
        if ls.get("locked"):
            ok, msg = self.p.set_locked(False)
            if not ok:
                return False, msg
        self._write(LOCKSTATE_FILE, {"locked": False})
        return True, "The child's account is not locked."

    # the PC's clock (since 1.4.6; see the notes at the top)
    def clock_setting(self):
        c = self._json(CLOCK_FILE)
        return c if c.get("align") else {}

    def time_describe(self, now=None):
        now = now or self.now()
        info_f = getattr(self.p, "time_info", None)
        try:
            info = info_f() if info_f else {}
        except OSError:
            info = {}
        off = now.astimezone().utcoffset()
        run = self._json(CLOCKRUN_FILE)
        server = None
        if "server_off" in run and run.get("boot") == self._boot():
            # since 1.4.8: the time server's view, and how long ago (by uptime, not the clock)
            server = {"off": run.get("server_off"), "error": run.get("server_error", ""),
                      "age": max(0.0, self._uptime() - run.get("server_up", 0))}
        return {"tz": info.get("tz", ""), "auto": info.get("auto"),
                "offset": off.total_seconds() if off is not None else None,
                "align": bool(self.clock_setting()),
                "last": {k: run.get(k) for k in ("ok", "message", "at")} if run.get("at") else None,
                "server": server}

    def set_clock_align(self, on, tz="", tz_win=""):
        """The parent's checkbox.  Returns (ok, message)."""
        if not hasattr(self.p, "time_info"):
            return False, "This PC can't do that."
        cfg = self.clock_setting()
        if on:
            if not (_zone_ok(tz) and _zone_ok(tz_win, allow_empty=True)):
                return False, "The time zone sent was not in the expected form."
            saved = cfg.get("saved") if cfg else self.p.auto_state()
            self._write(CLOCK_FILE, {"align": True, "tz": tz, "tz_win": tz_win, "saved": saved})
            self._log(f"clock: keep aligned switched on (time zone {tz_win or tz}; "
                      f"automatic time was {_auto_word(saved)})")
            ok, msg = self.clock_check(force=True)
            return True, "The PC will keep its clock aligned with yours.  " + msg
        if not cfg:
            return True, "The PC's clock was not being kept aligned."
        ok, msg = self.p.restore_auto(cfg.get("saved") or {})
        self._remove(CLOCK_FILE)
        self._log("clock: keep aligned switched off; automatic time put back to "
                  f"{_auto_word(cfg.get('saved'))}" + ("" if ok else f" - FAILED: {msg}"))
        if not ok:
            return False, "Stopped keeping the clock aligned, but its time setting could not be put back: " + msg
        return True, f"Stopped.  The PC's automatic time setting is back to {_auto_word(cfg.get('saved'))}."

    def clock_set(self, ts):
        """The parent app sets the clock to its own (only while aligned)."""
        if not self.clock_setting():
            return False, "The PC's clock is not set to be kept aligned."
        ok, msg = self.p.set_clock(ts)
        self._log("clock: set to the parent's time" + ("" if ok else f" - FAILED: {msg}"))
        if ok:
            self.clock_check(force=True, sync=False)      # and the time zone
        return ok, ("Clock set to match yours." if ok else "Could not set the clock: " + msg)

    def clock_check(self, force=False, sync=True):
        """At start (retrying) and hourly: keep the clock right.  (ok, message)."""
        if not hasattr(self.p, "time_info"):
            return True, ""
        up, boot = self._uptime(), self._boot()
        run = self._json(CLOCKRUN_FILE)
        if run.get("boot") != boot or up < run.get("last_up", 0) - 5:
            run = {"boot": boot, "boot_done": False}          # the PC has started again
        last = run.get("last_up")
        in_boot = not run.get("boot_done") and up < CLOCK_BOOT_WINDOW
        if not (force or in_boot or last is None or up - last >= CLOCK_EVERY):
            return True, ""
        cfg = self.clock_setting()
        try:
            info = self.p.time_info()
        except OSError as e:
            info = {"auto": None, "error": str(e)}
        done, ok = [], True
        if cfg:
            if info.get("auto") is False:
                a_ok, a_msg = self.p.set_auto_on()
                done.append("automatic time switched back on" if a_ok else f"could not switch automatic time on: {a_msg}")
                ok = ok and a_ok
            z_ok, z_msg = self.p.align_timezone(cfg)
            if z_msg:
                done.append(z_msg)
            ok = ok and z_ok
        if sync and (cfg or info.get("auto")):
            s_ok, s_msg = self.p.resync()
            done.append("synced with the time server" if s_ok else f"time sync failed: {s_msg}")
            ok = ok and s_ok
        elif sync and info.get("auto") is False:
            done.append("automatic time is off on this PC, so it was not synced")
        # Since 1.4.8: what the time server says now, so the log tells the truth.
        if hasattr(self.p, "server_offset"):
            try:
                off = float(self.p.server_offset())
                run.update(server_off=round(off, 1), server_error="", server_up=up)
                if abs(off) > SERVER_LIMIT:
                    done.append(f"the time server says this PC's clock is {describe_offset(off)} the correct time"
                                + (" even after syncing (Windows won't make a large correction itself)"
                                   if sync and (cfg or info.get("auto")) and ok else ""))
                    ok = ok and not (sync and (cfg or info.get("auto")))
            except (OSError, ValueError) as e:
                run.update(server_off=None, server_error=str(e)[:200], server_up=up)
        msg = "; ".join(done)
        run.update(last_up=up, ok=ok, message=msg, at=self.now().timestamp())
        if (ok and sync) or up >= CLOCK_BOOT_WINDOW:
            run["boot_done"] = True
        self._write(CLOCKRUN_FILE, run)
        if msg:
            self._log("clock: " + msg)
        return ok, msg

    # warnings
    def _due_warning(self, remaining, warn, sent):
        """The warning to show now (seconds point), or None."""
        pts = thresholds(warn)
        # Since 1.4.8 within WARN_SLACK of the point (was 30 s: warnings came
        # up to half a minute early); the tick wakes for each point, so a few
        # seconds is enough, and a point already passed still shows (late).
        current = [t for t in pts if remaining <= t + WARN_SLACK]
        if not current:
            return None
        t = min(current)
        return None if t in sent else t

    def _notify(self, text):
        self._log("warning shown: " + text)
        self.p.notify("Blighter Restrictor", text)

    def _warn_pending(self, pend):
        if not self.p.child_logged_in():
            return
        remaining = self._pending_left(pend)
        t = self._due_warning(remaining, pend.get("warn", 0), pend.get("sent", []))
        if t is None:
            return
        # No clock time in the text: the PC's clock may be wrong (the count isn't).
        mins = _minutes(remaining)
        verb = ACTION_WORDS[pend["action"]]
        what = (f"This PC will {verb} in {mins} minute{'s' if mins != 1 else ''}."
                if pend["action"] != "logout" else
                f"Blighter will log you out in {mins} minute{'s' if mins != 1 else ''}.")
        # Recorded BEFORE showing it (since 1.4.8): showing takes seconds on
        # Windows, and a minute check running meanwhile in another process
        # showed the same warning again.
        pend["sent"] = sorted(set(pend.get("sent", [])) | {p for p in thresholds(pend.get("warn", 0)) if p >= t})
        self._write(PENDING_FILE, pend)
        self._notify(what + "  Save your work now.")

    def _warn_lock(self, ls, key, lock_at, remaining, sched, unlock_text):
        sent = ls.get("sent", {}).get(key, [])
        t = self._due_warning(remaining, sched["warn"], sent)
        if t is None:
            return
        mins = _minutes(remaining)
        at = (self.now() + dt.timedelta(seconds=remaining)).strftime("%H:%M")
        then = "the PC will shut down" if sched["at_lock"] == "shutdown" else "you will be logged out"
        again = f"  You can log in again at {unlock_text}." if unlock_text else ""
        ls["sent"] = {key: sorted(set(sent) | {p for p in thresholds(sched["warn"]) if p >= t})}
        # The lock moment itself - NOT "now + remaining" after the warning,
        # which is seconds later on Windows (showing the box takes time).
        ls["announced"] = lock_at.timestamp()
        # Saved BEFORE showing it (since 1.4.8), so a minute check running at
        # the same time in another process doesn't show it a second time.
        self._write(LOCKSTATE_FILE, ls)
        self._notify(f"Login time ends in {mins} minute{'s' if mins != 1 else ''} (at {at}).  "
                     f"Save your work - {then}.{again}")

    # the minute check
    def tick(self, max_seconds=58):
        """Run by the PC's timer every minute (and when the parent changes
        something).  Keeps going for up to max_seconds when an event is due
        within the minute, so warnings and actions happen on time."""
        started = time.monotonic()
        try:
            self.clock_check()            # first, so the lock decision uses the corrected clock
        except Exception as e:            # never let the clock stop the login times
            self._log(f"clock: check failed: {e}")
        while True:
            wait = self._once()
            left = max_seconds - (time.monotonic() - started)
            if wait is None or wait > left:
                return
            self.sleep(max(1.0, min(wait, 5.0)))

    def _once(self):
        """One pass.  Returns seconds until the next thing due, or None."""
        now = self.now()
        ts = now.timestamp()
        due = []
        sched = self.schedule()
        ext = self.extension(now)
        if not ext and os.path.exists(self._path(EXTENSION_FILE)):
            self._remove(EXTENSION_FILE)
        ls = self._json(LOCKSTATE_FILE)
        ls.setdefault("locked", False)
        before = json.dumps(ls, sort_keys=True)
        st = state_at(sched, now, ext)
        admin = self.p.child_is_admin()
        enforce = st["limited"] and admin is False and bool(self.p.child_user()) and not self.p.bypassed()
        logged_in = self.p.child_logged_in() if (enforce or self.pending()) else False

        if enforce and not st["allowed"]:
            grace = ls.get("grace_until")
            ann = ls.get("announced")
            announced = bool(ann) and ts - 3600 <= ann <= ts + ANNOUNCE_SLACK
            if not ls["locked"] and logged_in and sched["warn"] and not grace and not announced:
                # Lock time arrived without the warnings (just applied, or the PC was asleep).
                grace = ts + sched["warn"] * 60
                ls["grace_until"] = grace
                self._log("lock time reached unannounced - warnings start now")
            if grace and grace > ts and logged_in:
                st = dict(st, allowed=True, next_lock=dt.datetime.fromtimestamp(grace))
        else:
            ls.pop("grace_until", None)

        if enforce and not st["allowed"]:
            was_locked = ls["locked"]
            ok, msg = self.p.set_locked(True)
            if ok:
                ls["locked"] = True
            else:
                self._log("could not lock: " + msg)
            ls.pop("grace_until", None)
            ls.pop("sent", None)
            ls.pop("announced", None)
            if logged_in:
                if not was_locked and sched["at_lock"] == "shutdown":
                    self._write(LOCKSTATE_FILE, ls)
                    self._log("lock time: shutting down")
                    self.p.power("shutdown")
                    return None
                self._log("lock time: logging the child out")
                self.p.logout()
        else:
            if ls["locked"]:
                ok, msg = self.p.set_locked(False)
                if ok:
                    ls["locked"] = False
                else:
                    self._log("could not unlock: " + msg)
            if enforce and st["next_lock"] and logged_in:
                remaining = (st["next_lock"] - now).total_seconds()
                key = st["next_lock"].strftime("%Y-%m-%d %H:%M")
                after = state_at(sched, st["next_lock"] + dt.timedelta(seconds=1), None)
                self._warn_lock(ls, key, st["next_lock"], remaining, sched, when_text(after["next_unlock"], now))
                due.append(remaining)
                due += [remaining - t for t in thresholds(sched["warn"]) if remaining - t > 0]
        if json.dumps(ls, sort_keys=True) != before:      # only when something changed
            self._write(LOCKSTATE_FILE, ls)

        pend = self.pending()
        if pend:
            remaining = self._pending_left(pend)
            if remaining <= 0:
                self._remove(PENDING_FILE)
                self._log(f"delayed {pend['action']} now")
                if pend["action"] == "logout":
                    if self.p.child_logged_in():
                        self.p.logout()
                else:
                    self.p.power(pend["action"])
                    return None
            else:
                self._warn_pending(pend)
                due.append(remaining)
                due += [remaining - t for t in thresholds(pend.get("warn", 0)) if remaining - t > 0]
        due = [d for d in due if d > 0]
        return min(due) if due else None
