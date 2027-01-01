"""Tests for agents: run with `python3 hosts/boxdesk/bin/test_agents.py`.

Herdr, the process table and the clock are stand-ins; state and transcripts live in a temporary
folder. Nothing here reaches the real Herdr or any session.
"""
import contextlib
import datetime
import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True  # no __pycache__ next to the scripts
loader = importlib.machinery.SourceFileLoader("agents", str(HERE / "agents"))
spec = importlib.util.spec_from_loader("agents", loader)
agents = importlib.util.module_from_spec(spec)
loader.exec_module(agents)

NOW = 1_800_000_000.0
HOUR = 3600
EMPTY = "text above\n\x1b[2m────\x1b[0m\n❯\xa0\r\n────\n  auto mode on\n"


def stamp(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat().replace("+00:00", "Z")


class FakeHerdr:
    """Sessions as {name: pane}; `closes` says whether /exit ends the process."""

    def __init__(self, case):
        self.case, self.calls, self.closes, self.start_error, self.name_held = case, [], True, None, 0
        self.list, self.tabs, self.procs, self.panes = [], {}, {}, {}

    def add(self, name, cwd, idle_hours, status="idle", label=None, children=(), session=None, focused=False):
        n = len(self.list) + 1
        pane, tab, pid, session = f"w2:p{n}", f"w2:t{n}", 1000 * n, session or f"sess-{name}"
        self.list.append({"agent": "claude", "name": name, "pane_id": pane, "tab_id": tab, "workspace_id": "w2",
                          "agent_status": status, "cwd": cwd, "focused": focused,
                          "agent_session": {"kind": "id", "value": session}})
        self.tabs[tab] = label or name
        self.panes[pane] = {"pane_id": pane, "tab_id": tab, "cwd": cwd, "agent": "claude"}
        self.procs[pid] = (1, "claude", "S", 100.0)
        self.panes[pane]["_pid"] = pid
        for i, (child, age) in enumerate(children, 1):
            self.procs[pid + i] = (pid, child, "S", 100.0 + age)
        self.case.transcript(session, NOW - idle_hours * HOUR)
        return pane

    def close(self, pane):
        self.procs.pop(self.panes[pane]["_pid"], None)
        self.panes[pane] |= {"agent": None, "_pid": None}
        self.list = [a for a in self.list if a["pane_id"] != pane]

    def __call__(self, *args, timeout=90):
        self.calls.append(args)
        match args[:2]:
            case ("agent", "list"):
                return {"agents": list(self.list)}
            case ("tab", "list"):
                return {"tabs": [{"tab_id": t, "label": l} for t, l in self.tabs.items()]}
            case ("workspace", "list"):
                return {"workspaces": [{"workspace_id": "w2"}]}
            case ("pane", "list"):
                return {"panes": list(self.panes.values())}
            case ("pane", "get"):
                if args[2] not in self.panes:
                    raise agents.HerdrError("pane_not_found")
                return {"pane": self.panes[args[2]]}
            case ("pane", "process-info"):
                pid = self.panes[args[3]]["_pid"]
                front = [{"name": "claude", "pid": pid}] if pid else [{"name": self.panes[args[3]].get("_front", "zsh"), "pid": 5}]
                return {"process_info": {"foreground_processes": front}}
            case ("pane", "current"):
                return {"pane": {"pane_id": os.environ["HERDR_PANE_ID"]}}
            case ("agent", "prompt"):
                self.case.assertEqual(args[3], "/exit")
                if self.closes:
                    self.close(args[2])
                return {}
            case ("agent", "start"):
                if self.name_held:
                    self.name_held -= 1
                    raise agents.HerdrError("agent_name_taken: agent name is already used")
                if self.start_error:
                    raise agents.HerdrError(self.start_error)
                return {}
            case ("tab", "create"):
                return {"root_pane": {"pane_id": "w2:pNEW"}}
            case ("pane", "send-keys"):
                return {}
        raise AssertionError(f"unexpected herdr {args}")

    def did(self, *start):
        return [c for c in self.calls if c[: len(start)] == start]


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        self.projects, self.state, self.keep_also = root / "projects", root / "state", root / "agents-keep"
        self.herdr = FakeHerdr(self)
        self.unit = "app-ghostty.scope"
        self.screens = {}
        clock = iter(range(10 ** 6))
        for name, value in {
            "PROJECTS": self.projects, "STATE": self.state, "KEEP_ALSO": self.keep_also, "herdr": self.herdr, "herdr_running": lambda: True,
            "proc_table": lambda: dict(self.herdr.procs), "own_unit": lambda: self.unit, "screen": lambda pane, lines=60: self.screens.get(pane, EMPTY),
        }.items():
            p = mock.patch.object(agents, name, value)
            p.start()
            self.addCleanup(p.stop)
        for name, value in {"time": lambda: NOW, "sleep": lambda s: None, "monotonic": lambda: next(clock)}.items():
            p = mock.patch.object(agents.time, name, value)
            p.start()
            self.addCleanup(p.stop)

    def transcript(self, session, *times, extra=()):
        d = self.projects / "-proj"
        d.mkdir(parents=True, exist_ok=True)
        rows = [{"type": "assistant", "timestamp": stamp(t)} for t in times] + list(extra)
        (d / f"{session}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        return d / f"{session}.jsonl"

    def run_cmd(self, *argv, env=None, tty=False):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env or {}), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch.object(agents.sys, "stdin", mock.Mock(isatty=lambda: tty)):
            if env is None:
                os.environ.pop("CLAUDECODE", None)
            try:
                rc = agents.main(list(argv))
            except SystemExit as e:
                rc = e.code
        return rc, out.getvalue(), err.getvalue()

    def parked(self):
        f = self.state / "parked.json"
        return json.loads(f.read_text()) if f.exists() else {}


class Park(Base):
    def test_only_sessions_unused_for_more_than_a_day(self):
        self.herdr.add("old", "/p/old", 25)
        self.herdr.add("almost", "/p/almost", 23.9)
        rc, out, _ = self.run_cmd("park", "--idle")
        self.assertEqual(rc, 0)
        self.assertEqual(list(self.parked()), ["old"])
        self.assertIn("almost: stays open, used 23.9 h ago", out)
        self.assertEqual(self.parked()["old"]["session"], "sess-old")

    def test_the_main_sessions_stay_by_name_tab_or_folder(self):
        for name in ("brain", "dotfiles", "homelab", "discord"):
            self.herdr.add(name, f"/p/x-{name}", 100)
        self.herdr.add(None, "/p/one", 100, label="brain", session="a")
        self.herdr.add(None, "/p/homelab", 100, label="other", session="b")
        self.run_cmd("park", "--idle")
        self.assertEqual(self.parked(), {})
        self.assertEqual(self.herdr.did("agent", "prompt"), [])

    def test_the_private_list_keeps_more_sessions_open(self):
        self.keep_also.write_text("# why\n\n garden  # all year\n")
        for name in ("garden", "old", "brain"):
            self.herdr.add(name, f"/p/{name}", 100)
        _, out, _ = self.run_cmd("list")
        self.assertEqual([l.split()[0] for l in out.splitlines() if "never parked" in l], ["garden", "brain"])
        self.run_cmd("park", "--idle")
        self.assertEqual(list(self.parked()), ["old"])

    def test_a_private_list_that_cannot_be_read_parks_nothing(self):
        self.keep_also.mkdir()
        self.herdr.add("old", "/p/old", 100)
        with self.assertRaises(OSError):
            self.run_cmd("park", "--idle")
        self.assertEqual((self.parked(), self.herdr.did("agent", "prompt")), ({}, []))

    def test_dry_run_changes_nothing(self):
        self.herdr.add("old", "/p/old", 30)
        _, out, _ = self.run_cmd("park", "--idle", "--dry-run")
        self.assertIn("old: would be parked", out)
        self.assertEqual((self.parked(), self.herdr.did("agent", "prompt")), ({}, []))

    def test_busy_blocked_unknown_and_focused_stay(self):
        for s in ("working", "blocked", "unknown"):
            self.herdr.add(s, f"/p/{s}", 50, status=s)
        self.herdr.add("here", "/p/here", 50, focused=True)
        self.run_cmd("park", "--idle")
        self.assertEqual(self.parked(), {})

    def test_a_job_started_later_keeps_it_open_and_helpers_do_not(self):
        self.herdr.add("server", "/p/server", 50, children=[("uv", 2), ("node", 900)])
        self.herdr.add("helpers", "/p/helpers", 50, children=[("uv", 2), ("npm", 5)])
        _, out, _ = self.run_cmd("park", "--idle")
        self.assertIn("server: stays open, running a job (node)", out)
        self.assertEqual(list(self.parked()), ["helpers"])

    def test_unsent_text_or_no_prompt_keeps_it_open(self):
        self.screens[self.herdr.add("typed", "/p/typed", 50)] = "❯\xa0please also\n"
        self.screens[self.herdr.add("dialog", "/p/dialog", 50)] = "Allow this?\n 1. Yes\n"
        _, out, _ = self.run_cmd("park", "--idle")
        self.assertIn("typed: stays open, has unsent text", out)
        self.assertIn("dialog: stays open, can't see its prompt", out)

    def cron(self, name, days, tool="CronCreate", id="t1", **fields):
        return {"type": "assistant", "timestamp": stamp(NOW - days * 24 * HOUR),
                "message": {"content": [{"type": "tool_use", "name": tool, "id": id, "input": fields}]}}

    def test_a_scheduled_task_from_this_week_keeps_it_open(self):
        make, drop = self.cron, lambda *a, **k: self.cron(*a, tool="CronDelete", **k)
        undated = {k: v for k, v in make("x", 3, id="t9").items() if k != "timestamp"}
        mention = {"type": "user", "timestamp": stamp(NOW - 60 * HOUR), "message": {"content": '"name": "CronCreate"'}}
        for name, extra in {
            "fresh": [make("a", 3)], "expired": [make("a", 9)],
            "deleted": [make("a", 3), drop("a", 2.5)],
            "one-left": [make("a", 3), make("a", 3, id="t3"), drop("a", 2.5)],
            "copies": [undated, mention],
        }.items():
            self.herdr.add(name, f"/p/{name}", 50)
            self.transcript(f"sess-{name}", NOW - 50 * HOUR, extra=extra)
        self.run_cmd("park", "--idle")
        self.assertEqual(sorted(self.parked()), ["copies", "deleted", "expired"])

    def test_unknown_last_use_keeps_it_open(self):
        self.herdr.add("odd", "/p/odd", 50)
        (self.projects / "-proj/sess-odd.jsonl").write_text('{"type":"summary"}\nnot json\n')
        _, out, _ = self.run_cmd("park", "--idle")
        self.assertIn("can't tell when it was last used", out)

    def test_a_session_that_does_not_close_is_left_and_reported(self):
        self.herdr.add("stuck", "/p/stuck", 50)
        self.herdr.closes = False
        rc, _, err = self.run_cmd("park", "--idle")
        self.assertEqual((rc, self.parked()), (1, {}))
        self.assertIn("didn't close", err)
        self.assertEqual(len(self.herdr.did("pane", "send-keys")), 1)

    def test_two_sessions_with_one_name_are_both_kept(self):
        self.herdr.add(None, "/a/web", 50, label="web", session="one")
        self.herdr.add(None, "/b/web", 50, label="web", session="two")
        self.run_cmd("park", "--idle")
        self.assertEqual({n: r["session"] for n, r in self.parked().items()}, {"web": "one", "web-2": "two"})

    def test_parking_by_name_is_for_the_owner(self):
        self.herdr.add("new", "/p/new", 1)
        rc, *_ = self.run_cmd("park", "new", env={"CLAUDECODE": "1", "HERDR_ENV": "1", "HERDR_PANE_ID": "w2:p1"})
        self.assertIn("only the owner", rc)
        self.assertEqual(self.run_cmd("park", "new", tty=True)[0], 0)
        self.assertEqual(list(self.parked()), ["new"])

    def test_desk_parks_only_its_test_agent_by_name(self):
        desk = self.herdr.add("desk", "/p/desk", 1)
        self.herdr.add("desk-test", "/p/desk-test", 1)
        self.herdr.add("money", "/p/money", 1)
        env = {"CLAUDECODE": "1", "HERDR_ENV": "1", "HERDR_PANE_ID": desk}
        self.assertIn("only the owner", self.run_cmd("park", "money", env=env)[0])
        self.assertEqual(self.run_cmd("park", "desk-test", env=env)[0], 0)
        self.assertEqual(list(self.parked()), ["desk-test"])


class Wake(Base):
    def setUp(self):
        super().setUp()
        self.brain = self.herdr.add("brain", "/p/brain", 1)
        self.other = self.herdr.add("money", "/p/money", 1)
        self.old = self.herdr.add("old", "/p/old", 50)
        self.run_cmd("park", "--idle")
        self.assertEqual(list(self.parked()), ["old"])

    def from_pane(self, pane, name="old"):
        return self.run_cmd("wake", name, env={"CLAUDECODE": "1", "HERDR_ENV": "1", "HERDR_PANE_ID": pane})

    def test_brain_wakes_by_id_in_the_same_tab(self):
        rc, out, _ = self.from_pane(self.brain)
        self.assertEqual(rc, 0)
        (start,) = self.herdr.did("agent", "start")
        self.assertEqual((start[2], start[6], start[-2:]), ("old", self.old, ("--resume", "sess-old")))
        self.assertEqual(self.parked(), {})
        self.assertIn("SendMessage", out)

    def test_others_are_refused(self):
        self.assertIn("money may not wake", self.from_pane(self.other)[0])
        self.assertIn("this caller may not", self.run_cmd("wake", "old")[0])  # no terminal, not Claude: e.g. a service
        self.assertIn("this caller may not", self.run_cmd("wake", "old", env={"CLAUDECODE": "1", "HERDR_ENV": ""})[0])
        self.assertEqual(self.herdr.did("agent", "start"), [])
        self.assertEqual(self.run_cmd("wake", "old", tty=True)[0], 0)

    def test_desk_hands_wakes_by_its_unit_but_not_proton(self):
        self.unit = "desk-hands.service"
        self.assertEqual(self.run_cmd("wake", "old")[0], 0)  # a service: no terminal, not Claude
        self.assertFalse(agents.may_wake("desk-hands", "proton"))
        self.assertTrue(agents.may_wake("desk-hands", "money"))

    def test_a_name_in_the_environment_is_not_a_unit(self):
        rc, *_ = self.run_cmd("wake", "old", env={"CLAUDECODE": "", "HERDR_ENV": "", "INVOCATION_ID": "x",
                                                   "SYSTEMD_UNIT": "desk-hands.service"})
        self.assertIn("this caller may not", rc)

    def test_a_waker_can_be_limited_to_named_sessions(self):
        with mock.patch.object(agents, "WAKERS", {"brain": "*", "helper": {"books"}}):
            self.assertTrue(agents.may_wake("helper", "books"))
            self.assertFalse(agents.may_wake("helper", "money"))
            self.assertTrue(agents.may_wake("brain", "money"))

    def test_a_tab_in_use_is_not_taken(self):
        self.herdr.panes[self.old]["_front"] = "nvim"
        self.from_pane(self.brain)
        (new,) = self.herdr.did("tab", "create")
        self.assertIn("--no-focus", new)
        self.assertEqual(self.herdr.did("agent", "start")[0][6], "w2:pNEW")

    def test_new_pane_ids_after_a_restart_are_found_by_label(self):
        self.herdr.panes["w2:p77"] = self.herdr.panes.pop(self.old) | {"pane_id": "w2:p77"}
        self.from_pane(self.brain)
        self.assertEqual(self.herdr.did("agent", "start")[0][6], "w2:p77")

    def test_a_question_at_start_is_shown_and_the_record_stays(self):
        self.herdr.start_error = "agent_not_ready: blocked"
        self.screens[self.old] = "\x1b[1mTrust this folder?\x1b[0m\n"
        rc, _, err = self.from_pane(self.brain)
        self.assertEqual(rc, 3)
        self.assertIn("Trust this folder?", err)
        self.assertEqual(list(self.parked()), ["old"])

    def test_a_name_herdr_still_holds_is_retried_but_not_forever(self):
        self.herdr.name_held = 3
        self.assertEqual(self.from_pane(self.brain)[0], 0)
        self.assertEqual(len(self.herdr.did("agent", "start")), 4)

    def test_a_name_that_stays_taken_leaves_it_parked(self):
        self.herdr.name_held = 10 ** 6
        self.assertEqual(self.from_pane(self.brain)[0], 3)
        self.assertEqual(list(self.parked()), ["old"])

    def test_unknown_open_and_lost(self):
        self.assertIn("nothing parked is called nope", self.from_pane(self.brain, "nope")[0])
        self.assertIn("already open", self.from_pane(self.brain, "money")[1])
        (self.projects / "-proj/sess-old.jsonl").unlink()
        self.assertIn("conversation is gone", self.from_pane(self.brain)[0])

    def test_resumed_by_hand_is_no_longer_parked(self):
        self.herdr.add("old", "/p/old", 0, session="sess-old")
        _, out, _ = self.run_cmd("list")
        self.assertIn("Parked: none", out)


class Reading(Base):
    def test_last_use_is_the_last_message_not_the_file_date(self):
        f = self.transcript("s", NOW - 40 * HOUR, NOW - 30 * HOUR, extra=[{"type": "custom-title", "timestamp": stamp(NOW)}])
        self.assertAlmostEqual(agents.last_used(str(f)), NOW - 30 * HOUR, delta=1)

    def test_a_subagent_still_writing_counts(self):
        f = self.transcript("s", NOW - 40 * HOUR)
        sub = f.with_suffix("") / "subagents/a.jsonl"
        sub.parent.mkdir(parents=True)
        sub.write_text("{}\n")
        os.utime(sub, (NOW, NOW))
        self.assertAlmostEqual(agents.last_used(str(f)), NOW, delta=1)

    def test_only_the_end_of_a_big_file_is_read(self):
        f = self.transcript("s", *[NOW - h * HOUR for h in range(60, 30, -1)])
        self.assertAlmostEqual(agents.last_used(str(f), tail=200), NOW - 31 * HOUR, delta=1)

    def test_prompt_line(self):
        t = agents.unsent_text
        self.assertEqual(t(EMPTY), "")
        self.assertEqual(t("❯ \x1b[2mTry \"fix the tests\"\x1b[22m\n"), "")
        self.assertEqual(t("❯ \x1b[7mT\x1b[27m\x1b[2mry this\x1b[22m\n"), "")
        self.assertEqual(t("❯ \x1b[0;2mTry this\x1b[0m\n"), "")
        self.assertEqual(t("❯ \x1b[38;2;200;2;7mreal\x1b[39m\n"), "real")  # colour numbers aren't styles
        self.assertEqual(t("❯ \x1b[38;5;2mreal\x1b[39m\n"), "real")
        self.assertEqual(t("❯ old message\n● answer\n❯ \n"), "")
        self.assertIsNone(t("no prompt here\n"))


if __name__ == "__main__":
    unittest.main()
