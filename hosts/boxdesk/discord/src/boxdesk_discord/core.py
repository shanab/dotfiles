"""The companion's core: spool -> turns -> notices, herdr polling, the watchdog, and what the slash
commands do. Discord-free: it talks to a Sender, a Herdr and a session runner, so tests use fakes.
"""
import asyncio
import json
import logging
import os
import tempfile
import time
from dataclasses import dataclass, field
from typing import Protocol

from . import turns, watchdog
from .config import Config
from .herdr import HerdrError, agent_state, has_label, is_live_claude, plugin_running, screen_tail
from .redact import cut, redact
from .spool import Position, SpoolReader

log = logging.getLogger("boxdesk_discord")

LIMIT = 2000
Buttons = list[tuple[str, str]]  # (custom_id, label)
WAIT_BUTTONS: Buttons = [("bw:screen", "Show screen"), ("bw:stop", "Stop turn")]


class Sender(Protocol):
    async def post(self, text: str, buttons: Buttons | None = None) -> list: ...
    async def edit(self, refs: list, text: str, buttons: Buttons | None = None) -> None: ...


class SessionRunner(Protocol):
    async def restart(self, resume: str | None) -> tuple[int, str]: ...


class ShellSessionRunner:
    def __init__(self, cmd: str = "discord-session"):
        self.cmd = cmd

    async def restart(self, resume: str | None) -> tuple[int, str]:
        args = [self.cmd, "restart"] + (["--resume", resume] if resume else ["--fresh"])
        proc = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.STDOUT)
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), 90)
        except asyncio.TimeoutError:
            proc.kill()
            return 124, "discord-session timed out"
        return proc.returncode or 0, out.decode(errors="replace")[-500:]


def code_block(text: str, room: int = LIMIT - 10) -> str:
    """A code block of the last lines that fit."""
    text = text.replace("```", "`\u200b``")
    lines = text.splitlines()
    while lines and len("\n".join(lines)) > room - 8:
        lines.pop(0)
    return "```\n" + "\n".join(lines) + "\n```"


def ago(seconds: float) -> str:
    s = int(max(0, seconds))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60:02d}s"
    return f"{s // 3600}h {s % 3600 // 60:02d}m"


@dataclass
class Waiting:
    refs: list
    what: str
    source: str  # notification, herdr, relay
    since: float


@dataclass
class State:
    pos: dict = field(default_factory=dict)
    tracker: dict = field(default_factory=dict)
    watch: dict = field(default_factory=dict)
    waiting: dict | None = None
    mode: str | None = None
    last_restart: dict | None = None  # {"ts", "reason"}
    outbox: list = field(default_factory=list)


class Companion:
    def __init__(self, cfg: Config, herdr, sender: Sender, runner: SessionRunner, clock=time.time,
                 plugin_check=plugin_running):
        self.cfg = cfg
        self.herdr = herdr
        self.sender = sender
        self.runner = runner
        self.clock = clock
        self.plugin_check = plugin_check
        self.state_path = os.path.join(cfg.state, "state.json")
        self.st = self._load()
        self.reader = SpoolReader(os.path.join(cfg.state, "spool.jsonl"), Position.from_json(self.st.pos))
        self.tracker = turns.Tracker(self.st.tracker)
        self.watch = watchdog.WatchState.from_json(self.st.watch)
        self.term: dict = {}
        self.blocked_since: float | None = None
        self.lock = asyncio.Lock()

    # -- state
    def _load(self) -> State:
        try:
            with open(self.state_path) as f:
                data = json.load(f)
            return State(**{k: v for k, v in data.items() if k in State.__dataclass_fields__})
        except (OSError, ValueError, TypeError):
            return State()

    def save(self) -> None:
        self.st.pos = self.reader.pos.to_json()
        self.st.tracker = self.tracker.to_json()
        self.st.watch = self.watch.to_json()
        os.makedirs(self.cfg.state, mode=0o700, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.cfg.state, prefix=".state.")
        with os.fdopen(fd, "w") as f:
            json.dump(self.st.__dict__, f)
        os.replace(tmp, self.state_path)

    @property
    def stopped_marker(self) -> str:
        return os.path.join(self.cfg.state, "stopped")

    # -- sending, with an outbox for when Discord is away
    async def post(self, text: str, buttons: Buttons | None = None) -> list:
        text = cut(text, LIMIT)
        try:
            return await self.sender.post(text, buttons)
        except Exception as e:  # gateway away, rate limit beyond discord.py's waiting
            log.warning("post failed (%s); queued", type(e).__name__)
            self.st.outbox = (self.st.outbox + [{"text": text, "buttons": buttons}])[-20:]
            return []

    async def flush_outbox(self) -> None:
        while self.st.outbox:
            item = self.st.outbox[0]
            try:
                await self.sender.post(item["text"], [tuple(b) for b in item["buttons"]] if item["buttons"] else None)
            except Exception:
                return
            self.st.outbox.pop(0)

    async def edit(self, refs: list, text: str, buttons: Buttons | None = None) -> None:
        if not refs:
            return
        try:
            await self.sender.edit(refs, cut(text, LIMIT), buttons)
        except Exception as e:
            log.warning("edit failed (%s)", type(e).__name__)

    async def screen(self, lines: int) -> str:
        try:
            return redact(screen_tail(await self.herdr.read(self.cfg.terminal), lines))
        except HerdrError as e:
            return f"(no screen: {e})"

    # -- waiting notices
    async def set_waiting(self, what: str, source: str) -> None:
        if self.st.waiting:
            return  # one at a time; the open one is still true
        scr = await self.screen(self.cfg.screen.notice_lines)
        head = f"⏳ boxdesk is waiting in the terminal: {what}\n"
        refs = await self.post(head + code_block(scr, LIMIT - len(head)), WAIT_BUTTONS)
        self.st.waiting = Waiting(refs, what, source, self.clock()).__dict__

    async def clear_waiting(self, sources: tuple = ("notification", "herdr", "relay")) -> None:
        w = self.st.waiting
        if not w or w["source"] not in sources:
            return
        self.st.waiting = None
        await self.edit(w["refs"], f"↪️ No longer waiting: {w['what']}")

    # -- spool
    async def handle(self, actions: list) -> None:
        for a in actions:
            if isinstance(a, turns.Notice):
                await self.post(a.text)
            elif isinstance(a, turns.Waiting):
                await self.set_waiting(a.what, "notification")
            elif isinstance(a, turns.NotWaiting):
                await self.clear_waiting()
            elif isinstance(a, turns.SessionStarted):
                if watchdog.session_started(self.watch):
                    how = "conversation resumed" if a.source == "resume" else "fresh session"
                    await self.post(f"✅ Back, {how}.")

    async def tick_spool(self) -> None:
        async with self.lock:
            for rec in self.reader.read():
                if rec.get("mode"):
                    self.st.mode = rec["mode"]
                await self.handle(self.tracker.feed(rec))
            await self.flush_outbox()
            self.save()

    # -- herdr: blocked terminal dialogs, and approvals the relay can't deliver
    async def active(self) -> bool:
        """True once the terminal has run under discord-session (the launcher label)."""
        if self.watch.managed:
            return True
        try:
            term = await self.herdr.get(self.cfg.terminal)
        except HerdrError:
            return False
        if term and has_label(term, self.cfg.launcher_label):
            self.watch.managed = True
            self.save()
        return self.watch.managed

    async def tick_herdr(self) -> None:
        try:
            self.term = await self.herdr.get(self.cfg.terminal)
        except HerdrError as e:
            log.warning("hc get failed: %s", e)
            return
        if not has_label(self.term, self.cfg.launcher_label):
            self.blocked_since = None  # not our session (or gone): the watchdog handles a missing one
            return
        now = self.clock()
        async with self.lock:
            if agent_state(self.term) == "blocked":
                self.blocked_since = self.blocked_since or now
            else:
                self.blocked_since = None
                await self.clear_waiting(("herdr",))
            approvals = self.tracker.open_approvals()
            if (self.blocked_since and not approvals
                    and now - self.blocked_since >= self.cfg.timing.blocked_notice_after_s):
                msg = (self.term.get("status") or {}).get("msg") or "a dialog"
                await self.set_waiting(cut(redact(msg), 300), "herdr")
            old = [a for a in approvals if now - a.ts / 1000 >= self.cfg.timing.approval_relay_check_s]
            if old and is_live_claude(self.term) and self.plugin_check(self.term.get("pid")) is False:
                a = old[0]
                await self.set_waiting(f"an approval for {a.tool} `{a.input}`, and the Discord relay is down. "
                                       "Answer it in the terminal", "relay")
            elif not approvals:
                await self.clear_waiting(("relay",))
            self.save()

    # -- watchdog
    async def tick_watchdog(self) -> None:
        if not self.cfg.watchdog:
            return
        try:
            term = await self.herdr.get(self.cfg.terminal)
        except HerdrError as e:
            log.warning("watchdog: hc get failed: %s", e)
            return
        obs = watchdog.Observation(
            now=self.clock(), term=term,
            plugin=self.plugin_check(term.get("pid")) if is_live_claude(term) else False,
            stopped=os.path.exists(self.stopped_marker))
        async with self.lock:
            d = watchdog.check(obs, self.watch, self.cfg.launcher_label, self.cfg.timing)
            self.save()
        if d.action == "restart":
            await self.restart(d.reason, resume=self.tracker.session_id)
        elif d.action == "give_up":
            await self.post(f"⚠️ The Discord session stopped again ({d.reason}): "
                            f"{self.cfg.timing.max_restarts} restarts in {int(self.cfg.timing.restart_window_min)} "
                            "minutes. I've stopped restarting it; use /restart when you want it back.")
        elif d.action == "not_back":
            scr = await self.screen(self.cfg.screen.notice_lines)
            head = "⚠️ The Discord session didn't come back. Its screen:\n"
            await self.post(head + code_block(scr, LIMIT - len(head)))

    async def restart(self, reason: str, resume: str | None, manual: bool = False) -> None:
        await self.post(f"♻️ Restarting the Discord session: {reason}.")
        async with self.lock:
            if manual:
                watchdog.manual_restart(self.watch, self.clock())
            self.st.last_restart = {"ts": self.clock(), "reason": reason}
            self.st.waiting = None
            self.save()
        code, out = await self.runner.restart(resume)
        if code != 0:
            log.warning("discord-session restart failed: %s", out)
            await self.post(f"⚠️ discord-session restart failed (exit {code}): {cut(redact(out), 300)}")

    # -- what the commands do (commands.py adds Discord around these)
    async def status_text(self, claude_version: str | None = None) -> str:
        try:
            term = await self.herdr.get(self.cfg.terminal)
        except HerdrError as e:
            term, err = {}, str(e)
        else:
            err = ""
        now = self.clock()
        if not term:
            line = f"Terminal `{self.cfg.terminal}`: missing" + (f" ({err})" if err else "")
        else:
            fg = (term.get("foreground") or {}).get("name") or "-"
            line = (f"Terminal `{self.cfg.terminal}`: {term.get('state')} · {fg} · agent "
                    f"{agent_state(term) or 'unknown'}")
            if not has_label(term, self.cfg.launcher_label):
                line += " · not started by discord-session (the watchdog leaves it alone)"
            if is_live_claude(term):
                seen = self.plugin_check(term.get("pid"))
                if seen is False:
                    line += " · ⚠️ plugin not running"
                elif seen is None:
                    line += " · ⚠️ plugin: can't check (/proc unreadable)"
        out = ["**boxdesk Discord session**", line]
        t = self.tracker.turn
        if t:
            o = "from Discord" if t.origin == "discord" else "not from Discord"
            out.append(f"Turn: {ago(now - t.start / 1000)}, {o}")
            for a in self.tracker.open_approvals():
                out.append(f"🔐 Waiting for your approval: {a.tool} `{a.input}`")
            icons = {"run": "…", "ok": "✓", "fail": "✗", "refused": "🛑"}
            for s in self.tracker.last_steps(5):
                sub = " (subagent)" if s.agent else ""
                out.append(f"• {s.tool}{sub} `{cut(s.input, 80)}` {icons.get(s.status, '')}".replace(" ``", ""))
        else:
            out.append("Turn: none (idle)")
        extra = [f"mode {self.st.mode or 'unknown'}"]
        if self.tracker.session_id:
            extra.append(f"session `{self.tracker.session_id[:8]}`")
        if claude_version:
            extra.append(f"Claude Code {claude_version}")
        if self.st.last_restart:
            r = self.st.last_restart
            extra.append(f"last restart {ago(now - r['ts'])} ago ({r['reason']})")
        if self.watch.gave_up:
            extra.append("⚠️ watchdog gave up")
        out.append(" · ".join(extra))
        return cut("\n".join(out), LIMIT)

    async def stop_turn(self) -> str:
        try:
            r = await self.herdr.interrupt(self.cfg.terminal)
            term = await self.herdr.get(self.cfg.terminal)
        except HerdrError as e:
            return f"⚠️ Couldn't stop: {e}"
        return f"Pressed {r.get('key', 'the stop key')} ({r.get('outcome', 'no report')}). Agent now: {agent_state(term) or 'unknown'}."

    async def screen_text(self, lines: int | None) -> str:
        n = max(1, min(lines or self.cfg.screen.default_lines, self.cfg.screen.max_lines))
        return code_block(await self.screen(n))
