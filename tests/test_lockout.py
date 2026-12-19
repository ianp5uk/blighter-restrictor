# -----------------------------------------------------------------------------
# Blighter Restrictor - tests for common/lockout.py (login times, warnings,
# delayed actions).
#
# Purpose: check the schedule rules and the PC-side engine with a pretend PC
# and a pretend clock, so every case (warnings at 15 and 5 minutes, lock at
# the end of a period, extra time, grace when the schedule is applied late,
# administrators never locked, fail-open on a bad file) runs in seconds.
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

import datetime as dt
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "common"))
import lockout  # noqa: E402

MON = dt.datetime(2026, 11, 30)   # a Monday


class Clock:
    """The PC's clock (t) and its uptime counter.  Setting t or sleeping is
    time passing; jump() is only the clock being corrected."""
    def __init__(self, t):
        self.t = t
        self.start = t
        self.jumped = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += dt.timedelta(seconds=s)

    def jump(self, seconds):
        self.t += dt.timedelta(seconds=seconds)
        self.jumped += seconds

    def uptime(self):
        return (self.t - self.start).total_seconds() - self.jumped + 1000


class FakePC:
    def __init__(self, folder):
        self.state_dir = folder
        self.user = "kid"
        self.admin = False
        self.locked = False
        self.logged_in = True
        self.notes = []
        self.events = []
        self.off = False
        self.boot = "boot-1"
        self.clock = None

    def child_user(self):
        return self.user

    def child_is_admin(self):
        return self.admin

    def set_locked(self, locked):
        # Like the real helpers: only a change is recorded.
        if locked != self.locked:
            self.events.append("lock" if locked else "unlock")
        self.locked = locked
        self.calls = getattr(self, "calls", 0) + 1
        return True, ""

    def child_logged_in(self):
        return self.logged_in

    def logout(self):
        self.logged_in = False
        self.events.append("logout")
        return True, ""

    def power(self, action):
        self.logged_in = False
        self.events.append(action)
        return True, ""

    def notify(self, title, text):
        self.notes.append(text)
        if getattr(self, "notify_takes", 0):          # Windows: showing the box takes seconds
            self.clock.sleep(self.notify_takes)

    # since 1.4.3 (set up by EngineTests.engine)
    def uptime(self):
        return self.clock.uptime()

    def boot_id(self):
        return self.boot

    def child_sessions(self):
        return ["s1"] if self.logged_in else []

    def bypassed(self):
        return self.off

    def log(self, text):
        self.logged = getattr(self, "logged", []) + [text]


def sched(days=None, warn=15, at_lock="logout", enabled=True):
    d = days if days is not None else [[["07:00", "21:00"]]] * 7
    return {"enabled": enabled, "days": d, "warn": warn, "at_lock": at_lock}


class Rules(unittest.TestCase):
    def test_validation(self):
        s, e = lockout.clean_schedule(sched())
        self.assertFalse(e)
        _, e = lockout.clean_schedule(sched(days=[[["21:00", "07:00"]]] + [[]] * 6))
        self.assertTrue(any("midnight" in x for x in e))
        s, e = lockout.clean_schedule(sched(days=[[["07:03", "08:59"]]] + [[]] * 6))
        self.assertFalse(e)                                  # any minute since 1.4.3
        _, e = lockout.clean_schedule(sched(days=[[["07:60", "08:00"]]] + [[]] * 6))
        self.assertTrue(e)
        _, e = lockout.clean_schedule(sched(days=[[["07:00", "12:00"], ["11:00", "13:00"]]] + [[]] * 6))
        self.assertTrue(any("overlap" in x for x in e))
        s, e = lockout.clean_schedule(sched(days=[[["15:00", "24:00"], ["07:00", "08:00"]]] + [[]] * 6))
        self.assertFalse(e)
        self.assertEqual(s["days"][0], [["07:00", "08:00"], ["15:00", "24:00"]])

    def test_state_and_midnight_join(self):
        days = [[["07:00", "08:00"], ["15:00", "24:00"]], [["00:00", "01:00"]]] + [[]] * 5
        s, _ = lockout.clean_schedule(sched(days=days))
        st = lockout.state_at(s, MON.replace(hour=23))
        self.assertTrue(st["allowed"])
        self.assertEqual(st["next_lock"], MON + dt.timedelta(days=1, hours=1))   # runs on past midnight
        st = lockout.state_at(s, MON.replace(hour=12))
        self.assertFalse(st["allowed"])
        self.assertEqual(st["next_unlock"], MON.replace(hour=15))
        self.assertFalse(lockout.state_at(lockout.empty_schedule(), MON)["limited"])

    def test_bad_file_fails_open(self):
        self.assertFalse(lockout.load_schedule("{not json")["enabled"])
        self.assertFalse(lockout.load_schedule('{"enabled": true, "days": []}')["enabled"])


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pc = FakePC(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def engine(self, clock):
        self.pc.clock = clock
        return lockout.Engine(self.pc, now=clock, sleep=clock.sleep)

    def run_minutes(self, eng, clock, minutes):
        for _ in range(minutes):
            eng.tick()
            clock.t = clock.t.replace(second=0, microsecond=0) + dt.timedelta(minutes=1)

    def test_warnings_then_logout(self):
        c = Clock(MON.replace(hour=20, minute=40))
        e = self.engine(c)
        self.assertTrue(e.set_schedule(sched())[0])
        self.run_minutes(e, c, 25)          # 20:40 .. 21:05
        self.assertEqual(len(self.pc.notes), 3, self.pc.notes)
        self.assertIn("15 minutes", self.pc.notes[0])
        self.assertIn("5 minutes", self.pc.notes[1])
        self.assertIn("1 minute ", self.pc.notes[2])
        self.assertIn("07:00 tomorrow", self.pc.notes[0])
        self.assertEqual(self.pc.events, ["lock", "logout"])
        self.assertTrue(self.pc.locked)
        c.t = MON.replace(hour=23)
        e.tick()
        self.assertEqual(self.pc.events, ["lock", "logout"])   # still locked, no new logout
        c.t = MON + dt.timedelta(days=1, hours=7, minutes=1)
        e.tick()
        self.assertFalse(self.pc.locked)

    def test_shutdown_at_lock(self):
        c = Clock(MON.replace(hour=20, minute=50))
        e = self.engine(c)
        e.set_schedule(sched(warn=5, at_lock="shutdown"))
        self.run_minutes(e, c, 15)
        self.assertEqual(len(self.pc.notes), 2)             # 5 and 1
        self.assertIn("shut down", self.pc.notes[0])
        self.assertIn("shutdown", self.pc.events)

    def test_applied_during_locked_time_gives_grace(self):
        c = Clock(MON.replace(hour=22))
        e = self.engine(c)
        e.set_schedule(sched(warn=15))
        e.tick()
        self.assertFalse(self.pc.locked)
        self.assertIn("15 minutes", self.pc.notes[0])
        self.run_minutes(e, c, 16)
        self.assertTrue(self.pc.locked)
        self.assertIn("logout", self.pc.events)
        self.assertEqual(len(self.pc.notes), 3)

    def test_not_logged_in_locks_at_once(self):
        self.pc.logged_in = False
        c = Clock(MON.replace(hour=22))
        e = self.engine(c)
        e.set_schedule(sched())
        e.tick()
        self.assertTrue(self.pc.locked)
        self.assertEqual(self.pc.notes, [])

    def test_no_warning_choice(self):
        c = Clock(MON.replace(hour=22))
        e = self.engine(c)
        e.set_schedule(sched(warn=0))
        e.tick()
        self.assertEqual(self.pc.events, ["lock", "logout"])

    def test_extra_time(self):
        c = Clock(MON.replace(hour=21, minute=30))
        self.pc.logged_in = False
        e = self.engine(c)
        e.set_schedule(sched())
        e.tick()
        self.assertTrue(self.pc.locked)
        self.assertTrue(e.set_extension("22:30")[0])
        e.tick()
        self.assertFalse(self.pc.locked)
        self.pc.logged_in = True
        c.t = MON.replace(hour=22, minute=15)
        e.tick()
        self.assertIn("15 minutes", self.pc.notes[-1])
        self.assertIn("22:30", self.pc.notes[-1])
        self.run_minutes(e, c, 17)
        self.assertTrue(self.pc.locked)
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, lockout.EXTENSION_FILE)))
        self.assertFalse(e.set_extension("21:00")[0])       # already passed

    def test_admin_never_locked(self):
        self.pc.admin = True
        c = Clock(MON.replace(hour=22))
        e = self.engine(c)
        self.assertFalse(e.set_schedule(sched())[0])
        e._write(lockout.SCHEDULE_FILE, sched())            # even if a schedule is there
        e.tick()
        self.assertEqual(self.pc.events, [])
        self.pc.admin = None
        e.tick()
        self.assertEqual(self.pc.events, [])

    def test_switched_off_unlocks(self):
        self.pc.logged_in = False
        c = Clock(MON.replace(hour=22))
        e = self.engine(c)
        e.set_schedule(sched())
        e.tick()
        self.assertTrue(self.pc.locked)
        self.pc.off = True
        e.tick()
        self.assertFalse(self.pc.locked)

    def test_schedule_off_unlocks_and_release(self):
        self.pc.logged_in = False
        c = Clock(MON.replace(hour=22))
        e = self.engine(c)
        e.set_schedule(sched())
        e.tick()
        e.set_schedule(sched(enabled=False))
        e.tick()
        self.assertFalse(self.pc.locked)
        e.set_schedule(sched())
        e.tick()
        self.assertTrue(e.release()[0])
        self.assertFalse(self.pc.locked)

    def test_never_unlocks_what_it_did_not_lock(self):
        c = Clock(MON.replace(hour=12))
        e = self.engine(c)
        e.tick()
        self.assertEqual(self.pc.events, [])

    def test_pending_15_and_5(self):
        c = Clock(MON.replace(hour=18))
        e = self.engine(c)
        ok, msg = e.set_pending("shutdown", 15)
        self.assertTrue(ok)
        self.assertIn("15 minutes", msg)
        self.assertEqual(len(self.pc.notes), 1)
        self.assertIn("15 minutes", self.pc.notes[0])
        self.assertNotIn("(at", self.pc.notes[0])           # no clock time: the clock may be wrong
        self.run_minutes(e, c, 16)
        self.assertEqual(len(self.pc.notes), 3)
        self.assertIn("5 minutes", self.pc.notes[1])
        self.assertIn("1 minute.", self.pc.notes[2])
        self.assertEqual(self.pc.events, ["shutdown"])
        self.assertIsNone(e.pending())

    def test_pending_on_time(self):
        """The action happens at its time, not up to a minute late."""
        c = Clock(MON.replace(hour=18, second=20))
        e = self.engine(c)
        e.set_pending("restart", 5)
        c.t = MON.replace(hour=18, minute=4, second=30)
        e.tick()
        self.assertEqual(self.pc.events, ["restart"])
        self.assertLessEqual(abs((c.t - MON.replace(hour=18, minute=5, second=20)).total_seconds()), 5)

    def test_pending_cancel_and_logout_not_logged_in(self):
        c = Clock(MON.replace(hour=18))
        e = self.engine(c)
        e.set_pending("logout", 5)
        ok, msg = e.cancel_pending()
        self.assertIn("cancelled", msg)
        self.assertIn("cancelled", self.pc.notes[-1])
        self.run_minutes(e, c, 7)
        self.assertEqual(self.pc.events, [])
        self.pc.logged_in = False
        ok, msg = e.set_pending("logout", 5)
        self.assertIn("not logged in", msg)
        self.assertIsNone(e.pending())

    # ---- since 1.4.8 ----
    def test_warnings_on_time_with_true_minutes(self):
        """Each warning comes at its point (not up to 30 s early) and says 5, not 6."""
        shown = []
        self.pc.notify = lambda title, text: shown.append((self.pc.clock.t, text))
        c = Clock(MON.replace(hour=20, minute=40))
        e = self.engine(c)
        e.set_schedule(sched())
        self.run_minutes(e, c, 21)
        self.assertEqual(len(shown), 3, shown)
        lock = MON.replace(hour=21)
        for (at, text), point, words in zip(shown, (900, 300, 60), ("15 minutes", "5 minutes", "1 minute ")):
            left = (lock - at).total_seconds()
            self.assertLessEqual(left, point + lockout.WARN_SLACK, (at, text))
            self.assertGreater(left, point - 10, (at, text))
            self.assertIn(words, text)

    def test_warning_not_shown_twice_by_a_second_check(self):
        """A minute check running in another process while the warning box is
        still opening must not show the same warning again."""
        c = Clock(MON.replace(hour=18))
        e = self.engine(c)
        real = self.pc.notify
        def notify(title, text, depth=[0]):
            real(title, text)
            if depth[0] == 0:
                depth[0] += 1
                lockout.Engine(self.pc, now=c, sleep=c.sleep)._once()   # the other process
                depth[0] -= 1
        self.pc.notify = notify
        e.set_pending("logout", 15)
        self.assertEqual(len(self.pc.notes), 1, self.pc.notes)
        e.cancel_pending()
        self.pc.notes.clear()
        c.t = MON.replace(hour=18, minute=20)                       # login time ends 18:35
        e._write(lockout.SCHEDULE_FILE, sched(days=[[["07:00", "18:35"]]] * 7))
        e._once()
        self.assertEqual(len(self.pc.notes), 1, self.pc.notes)     # the 15-minute lock warning, once

    # ---- since 1.4.3 ----
    def test_slow_warning_box_does_not_delay_lockout(self):
        """Showing the box takes seconds on Windows: the lock must still come on time."""
        self.pc.notify_takes = 5
        c = Clock(MON.replace(hour=20, minute=40))
        e = self.engine(c)
        e.set_schedule(sched())
        self.run_minutes(e, c, 25)
        self.assertEqual(len(self.pc.notes), 3, self.pc.notes)
        self.assertEqual(self.pc.events, ["lock", "logout"])
        self.assertNotIn("unannounced", " ".join(getattr(self.pc, "logged", [])))

    def test_logout_within_a_minute_of_lock_time(self):
        self.pc.notify_takes = 8
        c = Clock(MON.replace(hour=20, minute=58, second=30))
        e = self.engine(c)
        e._write(lockout.SCHEDULE_FILE, sched())
        when = {}
        orig = self.pc.logout
        def logout():
            when["t"] = c.t
            return orig()
        self.pc.logout = logout
        for _ in range(5):
            e.tick()
            c.t = c.t.replace(second=0, microsecond=0) + dt.timedelta(minutes=1)
        self.assertIn("t", when)
        self.assertLess(abs((when["t"] - MON.replace(hour=21)).total_seconds()), 60)

    def test_pending_ignores_clock_correction(self):
        c = Clock(MON.replace(hour=8))
        e = self.engine(c)
        e.set_pending("shutdown", 15)
        c.jump(2 * 3600)                                    # clock corrected 08:00 -> 10:00
        e.tick()
        self.assertEqual(self.pc.events, [])                # not early
        self.run_minutes(e, c, 16)
        self.assertEqual(self.pc.events, ["shutdown"])

    def test_pending_dropped_after_restart(self):
        c = Clock(MON.replace(hour=18))
        e = self.engine(c)
        e.set_pending("shutdown", 15)
        self.pc.boot = "boot-2"                             # restarted / power cut
        self.assertIsNone(e.pending())
        self.assertIsNone(e.describe()["pending"])
        self.run_minutes(e, c, 20)
        self.assertEqual(self.pc.events, [])

    def test_pending_dropped_when_uptime_restarts(self):
        c = Clock(MON.replace(hour=18))
        e = self.engine(c)
        e.set_pending("restart", 5)
        c.jumped += 5000                                    # uptime went back: a new start
        self.assertIsNone(e.pending())

    def test_pending_dropped_when_child_signs_out(self):
        c = Clock(MON.replace(hour=18))
        e = self.engine(c)
        e.set_pending("shutdown", 15)
        self.pc.logged_in = False                           # signed out (or out and in again)
        self.run_minutes(e, c, 20)
        self.assertEqual(self.pc.events, [])
        self.assertIsNone(e.pending())

    def test_shutdown_when_child_not_signed_in_still_happens(self):
        self.pc.logged_in = False
        c = Clock(MON.replace(hour=18))
        e = self.engine(c)
        ok, msg = e.set_pending("shutdown", 5)
        self.assertIn("not logged in", msg)
        self.run_minutes(e, c, 7)
        self.assertEqual(self.pc.events, ["shutdown"])

    def test_old_format_pending_dropped(self):
        c = Clock(MON.replace(hour=18))
        e = self.engine(c)
        e._write(lockout.PENDING_FILE, {"action": "shutdown", "at": 0, "warn": 5, "sent": []})
        e.tick()
        self.assertEqual(self.pc.events, [])
        self.assertIsNone(e.pending())

    def test_typed_time(self):
        t = lockout.typed_time
        self.assertEqual(t("9:05"), ("09:05", ""))
        self.assertEqual(t("0905"), ("09:05", ""))
        self.assertEqual(t(" 21:37 "), ("21:37", ""))
        self.assertEqual(t("00:00"), ("00:00", ""))
        self.assertEqual(t("24:00", end=True), ("24:00", ""))
        for bad in ("", "9", "25:00", "12:60", "1:2", "ab:cd", "24:01"):
            self.assertEqual(t(bad)[0], "", bad)
        self.assertIn("24:00", t("00:00", end=True)[1])
        self.assertEqual(t("24:00")[0], "")

    def test_describe_has_clock(self):
        c = Clock(MON.replace(hour=20))
        e = self.engine(c)
        self.assertEqual(e.describe()["clock"], MON.replace(hour=20).timestamp())

    def test_describe(self):
        c = Clock(MON.replace(hour=20))
        e = self.engine(c)
        e.set_schedule(sched())
        d = e.describe()
        self.assertTrue(d["allowed"])
        self.assertEqual(d["next_lock"], "21:00")
        self.assertTrue(d["enforced"])



class ClockPC(FakePC):
    """FakePC with a system clock setting (since 1.4.6)."""
    def __init__(self, folder):
        super().__init__(folder)
        self.auto, self.tz, self.net = False, "Europe/Paris", True
        self.calls = []

    def time_info(self):
        return {"tz": self.tz, "auto": self.auto}

    def auto_state(self):
        return {"auto": self.auto}

    def set_auto_on(self):
        self.calls.append("auto on")
        self.auto = True
        return True, ""

    def restore_auto(self, saved):
        self.calls.append(f"restore {saved.get('auto')}")
        self.auto = saved.get("auto")
        return True, ""

    def align_timezone(self, cfg):
        if self.tz == cfg["tz"]:
            return True, ""
        old, self.tz = self.tz, cfg["tz"]
        return True, f"time zone set to {self.tz} (was {old})"

    def resync(self):
        self.calls.append("resync")
        return (True, "") if self.net else (False, "no network")

    def set_clock(self, ts):
        self.calls.append("set")
        return True, ""


class ClockTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pc = ClockPC(self.tmp.name)
        self.c = Clock(MON.replace(hour=10))
        self.c.jumped = 970                                 # uptime 30 s: just started
        self.pc.clock = self.c
        self.e = lockout.Engine(self.pc, now=self.c, sleep=self.c.sleep)

    def tearDown(self):
        self.tmp.cleanup()

    def minutes(self, n):
        for _ in range(n):
            self.e.clock_check()
            self.c.sleep(60)

    def test_unticked_manual_never_touched(self):
        self.minutes(120)
        self.assertNotIn("resync", self.pc.calls)
        self.assertFalse(self.pc.auto)
        self.assertEqual(self.pc.tz, "Europe/Paris")

    def test_unticked_auto_nudged_at_start_then_hourly(self):
        self.pc.auto = True
        self.pc.net = False
        self.minutes(3)                                     # network not up: retried each minute
        self.assertEqual(self.pc.calls.count("resync"), 3)
        self.pc.net = True
        self.minutes(1)                                     # works: stop retrying
        self.minutes(30)
        self.assertEqual(self.pc.calls.count("resync"), 4)
        self.minutes(40)                                    # an hour after the last one
        self.assertEqual(self.pc.calls.count("resync"), 5)

    def test_tick_untick_restores_manual(self):
        ok, _ = self.e.set_clock_align(True, "Europe/London", "GMT Standard Time")
        self.assertTrue(ok)
        self.assertTrue(self.pc.auto)
        self.assertEqual(self.pc.tz, "Europe/London")
        self.pc.auto, self.pc.tz = False, "Asia/Tokyo"      # changed on the PC
        self.c.sleep(3600)
        self.e.clock_check()
        self.assertTrue(self.pc.auto)
        self.assertEqual(self.pc.tz, "Europe/London")
        self.assertTrue(self.e.describe()["time"]["align"])
        ok, _ = self.e.set_clock_align(False)
        self.assertTrue(ok)
        self.assertFalse(self.pc.auto)                      # manual again
        self.assertEqual(self.pc.tz, "Europe/London")       # the zone stays corrected
        self.assertFalse(self.e.describe()["time"]["align"])

    def test_tick_untick_keeps_automatic(self):
        self.pc.auto = True
        self.e.set_clock_align(True, "Europe/London", "")
        self.e.set_clock_align(False)
        self.assertTrue(self.pc.auto)

    def test_set_clock_only_when_aligned(self):
        self.assertFalse(self.e.clock_set(MON.timestamp())[0])
        self.e.set_clock_align(True, "Europe/London", "")
        self.assertTrue(self.e.clock_set(MON.timestamp())[0])
        self.assertIn("set", self.pc.calls)

    def test_bad_zone_refused(self):
        self.assertFalse(self.e.set_clock_align(True, "Europe/London; rm -rf /", "")[0])

    # ---- since 1.4.8: the time server's view ----
    def test_server_offset_recorded_and_logged_truthfully(self):
        self.pc.auto = True
        self.pc.server_offset = lambda: 72000.0            # 20 h ahead; the "sync" didn't fix it
        logged = []
        self.pc.log = logged.append
        ok, msg = self.e.clock_check(force=True)
        self.assertFalse(ok)
        self.assertIn("about 20 hours ahead of", msg)
        self.assertIn("even after syncing", msg)
        self.assertTrue(any("20 hours" in x for x in logged))
        srv = self.e.describe()["time"]["server"]
        self.assertEqual(srv["off"], 72000.0)
        self.assertLess(srv["age"], 5)

    def test_server_offset_unreachable_is_not_a_failure(self):
        self.pc.auto = True
        def fail():
            raise OSError("timed out")
        self.pc.server_offset = fail
        ok, msg = self.e.clock_check(force=True)
        self.assertTrue(ok)
        srv = self.e.describe()["time"]["server"]
        self.assertIsNone(srv["off"])
        self.assertIn("timed out", srv["error"])

    def test_server_offset_manual_time_only_reported(self):
        """Not aligned, automatic time off: nothing is changed, the error is just reported."""
        self.pc.server_offset = lambda: -600.0
        ok, msg = self.e.clock_check(force=True)
        self.assertTrue(ok)
        self.assertNotIn("resync", self.pc.calls)
        self.assertIn("about 10 minutes behind", msg)
        self.assertNotIn("even after", msg)


class SntpTests(unittest.TestCase):
    """sntp_offset against a local stand-in time server (since 1.4.8)."""
    def serve(self, server_ahead):
        import socket, struct, threading
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        def answer():
            data, addr = sock.recvfrom(512)
            t = time.time() + server_ahead + lockout.NTP_EPOCH
            st = struct.pack("!II", int(t), int((t % 1) * 2 ** 32))
            sock.sendto(bytes([0x24, 2]) + bytes(30) + st + st, addr)   # server, stratum 2
            sock.close()
        threading.Thread(target=answer, daemon=True).start()
        return sock.getsockname()[1]

    def test_offset_sign_and_size(self):
        import socket
        port = self.serve(3600)                            # the server is an hour ahead of us
        real = socket.getaddrinfo
        socket.getaddrinfo = lambda h, p, *a: real("127.0.0.1", port, *a)
        try:
            off = lockout.sntp_offset("time.example")
        finally:
            socket.getaddrinfo = real
        self.assertAlmostEqual(off, -3600, delta=1)        # so this PC is an hour behind

    def test_describe_offset(self):
        self.assertEqual(lockout.describe_offset(170), "about 3 minutes ahead of")
        self.assertEqual(lockout.describe_offset(-72000), "about 20 hours behind")
        self.assertEqual(lockout.describe_offset(3 * 86400), "about 3 days ahead of")


if __name__ == "__main__":
    unittest.main()
