"""Tests for boxbox-room: run with `python3 hosts/boxdesk/bin/test_boxbox_room.py`.

The data collection and the notify command are injected: a fake ssh prints canned Proxmox output,
a fake notify records its arguments, and a fake meminfo stands in for boxdesk. Nothing here reaches
boxbox or Discord.
"""
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE / "boxbox-room"
GB = 1024 ** 3

sys.dont_write_bytecode = True  # no __pycache__ next to the scripts
loader = importlib.machinery.SourceFileLoader("boxbox_room", str(SCRIPT))
spec = importlib.util.spec_from_loader("boxbox_room", loader)
room = importlib.util.module_from_spec(spec)
loader.exec_module(room)


def rrd(cpus):
    return json.dumps([{"time": i, "cpu": c} for i, c in enumerate(cpus)])


def remote_output(avail=5.5 * GB, swap_used=0, pool_used_kib=375415690, hour=(0.02, None, 0.03),
                  week=(0.01, 0.11, None)):
    return "\n".join([
        "@@free",
        "               total        used        free      shared  buff/cache   available",
        f"Mem:     31309094912 25396662272  5090828288    42377216  1276063744  {int(avail)}",
        f"Swap:     8589930496 {int(swap_used)}  8589930496",
        "@@qm",
        "      VMID NAME                 STATUS     MEM(MB)    BOOTDISK(GB) PID       ",
        "       100 Win11-VM             stopped    12288            350.00 0         ",
        "       101 boxarr               running    4096              50.00 1644      ",
        "       104 boxdesk              running    14336            120.00 1726      ",
        "@@pvesm",
        "Name             Type     Status     Total (KiB)      Used (KiB) Available (KiB)        %",
        "local             dir     active        98497780        23342216        70106016   23.70%",
        f"local-lvm     lvmthin     active       854966272       {pool_used_kib}       479550581   43.91%",
        "@@hour", rrd(hour), "",
        "@@week", rrd(week), "",
    ])


MEMINFO = """MemTotal:       14277332 kB
MemFree:          500000 kB
MemAvailable:    3342980 kB
SwapTotal:      15236188 kB
SwapFree:        8179476 kB
"""


def boxdesk(avail_gb=3.4):
    return {"memory": {"total": 14 * GB, "available": int(avail_gb * GB)},
            "swap": {"total": 15 * GB, "used": 7 * GB}}


def report(boxbox_text=None, desk_avail=3.4, error="ssh boxbox failed (exit 255)"):
    if boxbox_text is None:
        return {"boxbox": None, "boxbox_error": error, "boxdesk": boxdesk(desk_avail)}
    return {"boxbox": room.parse_boxbox(boxbox_text), "boxbox_error": None, "boxdesk": boxdesk(desk_avail)}


class Parsing(unittest.TestCase):
    def test_numbers(self):
        box = room.parse_boxbox(remote_output())
        self.assertAlmostEqual(box["memory"]["total"] / GB, 29.16, places=2)
        self.assertAlmostEqual(box["memory"]["available"] / GB, 5.5, places=2)
        self.assertEqual(box["swap"]["used"], 0)
        self.assertAlmostEqual(box["cpu"]["hour_average"], 0.025)  # nulls skipped
        self.assertAlmostEqual(box["cpu"]["week_highest"], 0.11)
        self.assertEqual(box["pool"]["used_percent"], 43.9)
        self.assertEqual([(v["name"], v["status"], v["memory"] // 2**20) for v in box["vms"]],
                         [("Win11-VM", "stopped", 12288), ("boxarr", "running", 4096),
                          ("boxdesk", "running", 14336)])

    def test_meminfo(self):
        desk = room.parse_meminfo(MEMINFO)
        self.assertEqual(desk["memory"]["available"], 3342980 * 1024)
        self.assertEqual(desk["swap"]["used"], (15236188 - 8179476) * 1024)

    def test_incomplete_answer_is_unreadable(self):
        with self.assertRaises(room.Unreadable):
            room.parse_boxbox("Permission denied\n")

    def test_missing_rrd_and_pool(self):
        text = remote_output().replace("local-lvm", "other-pool")
        text = text.split("@@hour")[0]
        box = room.parse_boxbox(text)
        self.assertIsNone(box["pool"])
        self.assertIsNone(box["cpu"]["hour_average"])
        self.assertEqual(room.shortages({"boxbox": box, "boxdesk": boxdesk()}), {})


class Thresholds(unittest.TestCase):
    def keys(self, **kw):
        desk = kw.pop("desk_avail", 3.4)
        return set(room.shortages(report(remote_output(**kw), desk_avail=desk)))

    def test_all_fine(self):
        self.assertEqual(self.keys(), set())

    def test_boxbox_memory(self):
        self.assertEqual(self.keys(avail=1.9 * GB), {"boxbox-memory"})
        self.assertEqual(self.keys(avail=2 * GB), set())

    def test_boxbox_swap(self):
        self.assertEqual(self.keys(swap_used=1.1 * GB), {"boxbox-swap"})
        self.assertEqual(self.keys(swap_used=1 * GB), set())

    def test_cpu_hour_average(self):
        self.assertEqual(self.keys(hour=(0.9, 0.8, None)), {"boxbox-cpu"})
        self.assertEqual(self.keys(hour=(0.8, 0.8)), set())
        # The week's highest alone never alerts.
        self.assertEqual(self.keys(week=(0.99,)), set())

    def test_pool(self):
        self.assertEqual(self.keys(pool_used_kib=int(854966272 * 0.86)), {"boxbox-disk"})
        self.assertEqual(self.keys(pool_used_kib=int(854966272 * 0.85)), set())

    def test_boxdesk_memory(self):
        self.assertEqual(self.keys(desk_avail=0.9), {"boxdesk-memory"})
        self.assertEqual(self.keys(desk_avail=1.0), set())

    def test_unreadable_boxbox_still_judges_boxdesk(self):
        self.assertEqual(set(room.shortages(report(None, desk_avail=0.5))), {"boxdesk-memory"})


class OnlyOnce(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.state = {}
        self.now = 1_800_000_000

    def run_once(self, rep, hours=1):
        self.now += int(hours * 3600)
        self.state, fresh = room.watch(rep, self.state, self.now,
                                       lambda title, message: self.sent.append((title, message)))
        return fresh

    def test_alerts_once_then_again_after_recovery(self):
        low = report(remote_output(avail=1 * GB))
        self.assertEqual(self.run_once(low), ["boxbox-memory"])
        self.assertEqual(self.run_once(low), [])
        self.assertEqual(self.run_once(low), [])
        self.assertEqual(len(self.sent), 1)
        self.assertIn("1.0 GB", self.sent[0][1])
        self.run_once(report(remote_output()))  # recovered
        self.assertEqual(self.state["alerted"], [])
        self.assertEqual(self.run_once(low), ["boxbox-memory"])
        self.assertEqual(len(self.sent), 2)

    def test_several_conditions_in_one_message_and_new_ones_later(self):
        self.run_once(report(remote_output(avail=1 * GB, swap_used=2 * GB)))
        self.assertEqual(len(self.sent), 1)
        self.assertIn("memory", self.sent[0][1])
        self.assertIn("swap", self.sent[0][1])
        self.assertEqual(self.run_once(report(remote_output(avail=1 * GB, swap_used=2 * GB),
                                              desk_avail=0.5)), ["boxdesk-memory"])
        self.assertNotIn("swap", self.sent[1][1])

    def test_unreadable_alerts_once_after_three_hours(self):
        self.run_once(report(remote_output()))
        down = report(None)
        self.assertEqual(self.run_once(down), [])
        self.assertEqual(self.run_once(down), [])
        self.assertEqual(self.run_once(down), ["boxbox-unreadable"])
        self.assertIn("3 hours", self.sent[0][1])
        self.assertEqual(self.run_once(down), [])
        self.assertEqual(self.run_once(down, hours=10), [])
        self.assertEqual(len(self.sent), 1)
        self.run_once(report(remote_output()))  # readable again: cleared
        self.assertNotIn("boxbox-unreadable", self.state["alerted"])
        for _ in range(3):
            self.run_once(down)
        self.assertEqual(len(self.sent), 2)

    def test_unreadable_from_the_start_counts_from_first_failure(self):
        down = report(None)
        self.assertEqual(self.run_once(down), [])
        self.assertEqual(self.run_once(down, hours=2.5), [])
        self.assertEqual(self.run_once(down, hours=0.5), ["boxbox-unreadable"])

    def test_unreadable_keeps_earlier_boxbox_alerts(self):
        low = report(remote_output(avail=1 * GB))
        self.run_once(low)
        self.run_once(report(None))
        self.assertIn("boxbox-memory", self.state["alerted"])
        self.assertEqual(self.run_once(low), [])  # no repeat after the gap
        self.assertEqual(len(self.sent), 1)

    def test_failed_notify_retries_next_run(self):
        low = report(remote_output(avail=1 * GB))

        def broken(title, message):
            raise subprocess.CalledProcessError(1, "notify")

        with self.assertRaises(subprocess.CalledProcessError):
            room.watch(low, self.state, self.now, broken)
        self.assertEqual(self.state, {})  # the caller saves nothing
        self.assertEqual(self.run_once(low), ["boxbox-memory"])


class Command(unittest.TestCase):
    """The whole script, with a fake ssh, a fake notify and a fake meminfo."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        (self.dir / "meminfo").write_text(MEMINFO)
        self.log = self.dir / "notify.log"
        self.write_ssh(remote_output())
        notify = self.dir / "notify"
        notify.write_text(f"#!{sys.executable}\nimport json, sys\n"
                          f"open({str(self.log)!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n")
        notify.chmod(0o755)
        self.env = dict(os.environ, BOXBOX_ROOM_SSH=str(self.dir / "ssh"),
                        BOXBOX_ROOM_NOTIFY=str(notify), BOXBOX_ROOM_MEMINFO=str(self.dir / "meminfo"),
                        XDG_STATE_HOME=str(self.dir / "state"), PATH="/usr/bin:/bin")

    def tearDown(self):
        self.tmp.cleanup()

    def write_ssh(self, output, code=0):
        (self.dir / "out").write_text(output)
        ssh = self.dir / "ssh"
        ssh.write_text(f"#!/bin/sh\ncat {self.dir / 'out'}\nexit {code}\n")
        ssh.chmod(0o755)

    def run_script(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], env=self.env,
                              capture_output=True, text=True, timeout=30)

    def sent(self):
        return [json.loads(l) for l in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_text(self):
        out = self.run_script()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("5.5 GB available of 29.2 GB", out.stdout)
        self.assertIn("44% used", out.stdout)
        self.assertIn("Win11-VM", out.stdout)
        self.assertIn("18.0 GB of memory given to the running ones", out.stdout)
        self.assertIn("3.2 GB available of 13.6 GB", out.stdout)
        self.assertIn("Nothing is short.", out.stdout)

    def test_json(self):
        out = self.run_script("--json")
        data = json.loads(out.stdout)
        self.assertEqual(data["boxbox"]["pool"]["used_percent"], 43.9)
        self.assertEqual(data["short"], {})

    def test_unreadable_text(self):
        self.write_ssh("", code=255)
        out = self.run_script()
        self.assertEqual(out.returncode, 1)
        self.assertIn("can't be read", out.stdout)
        self.assertIn("boxdesk", out.stdout)

    def test_watch_once(self):
        self.write_ssh(remote_output(avail=1 * GB))
        for _ in range(2):
            out = self.run_script("--watch")
            self.assertEqual(out.returncode, 0, out.stderr)
        sent = self.sent()
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][0], "boxbox-room: running short")
        state = json.loads((self.dir / "state/boxbox-room/state.json").read_text())
        self.assertEqual(state["alerted"], ["boxbox-memory"])

    def test_watch_failed_notify_exits_1(self):
        self.write_ssh(remote_output(avail=1 * GB))
        self.env["BOXBOX_ROOM_NOTIFY"] = "/bin/false"
        out = self.run_script("--watch")
        self.assertEqual(out.returncode, 1)
        self.assertFalse((self.dir / "state/boxbox-room/state.json").exists())


if __name__ == "__main__":
    unittest.main()
