"""Turn tracking from the spool: one state machine for the session (spec section 7.1).

Pure: feed() takes one spool record and returns actions for the companion to carry out.
"""
from dataclasses import asdict, dataclass, field

from .hookrec import is_reply, is_step

MAX_STEPS = 20

WAITING_NOTIFICATIONS = {
    "elicitation_dialog": "an MCP server's form",
    "elicitation_url_dialog": "an MCP server asks to open a URL",
    "agent_needs_input": "a question in the terminal",
}


@dataclass
class Step:
    tool: str
    input: str = ""
    tuid: str | None = None
    ih: str | None = None
    agent: str | None = None
    ts: int = 0
    status: str = "run"  # run, ok, fail, refused


@dataclass
class Approval:
    tuid: str
    tool: str
    input: str = ""
    ts: int = 0


@dataclass
class Turn:
    pid: str | None
    origin: str = "other"
    chat: str | None = None
    mid: str | None = None
    start: int = 0
    steps: list = field(default_factory=list)
    replied: int = 0  # ts of the last reply tool call
    approvals: dict = field(default_factory=dict)
    nudged: bool = False


# Actions
@dataclass
class Notice:
    kind: str  # failure, usage, fallback
    text: str


@dataclass
class Waiting:
    what: str


@dataclass
class NotWaiting:
    pass


@dataclass
class SessionStarted:
    sid: str
    source: str | None


@dataclass
class SessionEnded:
    reason: str | None


@dataclass
class TurnEnded:
    pid: str | None


class Tracker:
    def __init__(self, state: dict | None = None):
        state = state or {}
        self.session_id: str | None = state.get("session_id")
        self.turn: Turn | None = None
        t = state.get("turn")
        if t:
            self.turn = Turn(**{**t, "steps": [Step(**s) for s in t.get("steps", [])],
                                "approvals": {k: Approval(**a) for k, a in t.get("approvals", {}).items()}})

    def to_json(self) -> dict:
        return {"session_id": self.session_id, "turn": asdict(self.turn) if self.turn else None}

    # -- queries
    def open_approvals(self) -> list[Approval]:
        return list(self.turn.approvals.values()) if self.turn else []

    def last_steps(self, n: int = 5) -> list[Step]:
        return self.turn.steps[-n:] if self.turn else []

    # -- events
    def _new_turn(self, rec: dict, origin: str = "other") -> Turn:
        self.turn = Turn(pid=rec.get("pid"), origin=origin, chat=rec.get("chat"), mid=rec.get("mid"),
                         start=rec.get("ts", 0))
        return self.turn

    def _turn_for(self, rec: dict) -> Turn:
        if self.turn is None or (rec.get("pid") and rec.get("pid") != self.turn.pid):
            return self._new_turn(rec)
        return self.turn

    def _find_step(self, tuid: str | None) -> Step | None:
        if not self.turn or not tuid:
            return None
        return next((s for s in reversed(self.turn.steps) if s.tuid == tuid), None)

    def feed(self, rec: dict) -> list:
        ev = rec.get("ev")
        if rec.get("sid") and self.session_id and rec["sid"] != self.session_id and ev != "SessionStart":
            # an event from another session (a claude -p run with the same settings): not ours
            return []
        handler = getattr(self, "_on_" + str(ev), None)
        return handler(rec) if handler else []

    def _on_SessionStart(self, rec):
        self.session_id = rec.get("sid")
        self.turn = None
        return [SessionStarted(rec.get("sid"), rec.get("src"))]

    def _on_SessionEnd(self, rec):
        self.turn = None
        return [NotWaiting(), SessionEnded(rec.get("src"))]

    def _on_UserPromptSubmit(self, rec):
        self._new_turn(rec, rec.get("origin") or "other")
        return [NotWaiting()]

    def _on_PreToolUse(self, rec):
        t = self._turn_for(rec)
        tool = rec.get("tool")
        if is_reply(tool):
            t.replied = rec.get("ts", 0)
        elif is_step(tool):
            t.steps.append(Step(tool=tool, input=rec.get("input", ""), tuid=rec.get("tuid"), ih=rec.get("ih"),
                                agent=rec.get("agent"), ts=rec.get("ts", 0)))
            del t.steps[:-MAX_STEPS]
        return [NotWaiting()]

    def _on_PermissionRequest(self, rec):
        t = self._turn_for(rec)
        # PermissionRequest carries no tool_use_id: match the latest running step with the same input
        step = next((s for s in reversed(t.steps) if s.status == "run" and s.tool == rec.get("tool")
                     and (not rec.get("ih") or s.ih == rec.get("ih"))), None)
        tuid = step.tuid if step and step.tuid else f"pr:{rec.get('ts', 0)}"
        t.approvals[tuid] = Approval(tuid=tuid, tool=rec.get("tool", ""), input=rec.get("input", ""),
                                     ts=rec.get("ts", 0))
        return []

    def _close(self, rec, status: str):
        t = self._turn_for(rec)
        tuid = rec.get("tuid")
        step = self._find_step(tuid)
        if step:
            step.status = status
        if tuid and tuid in t.approvals:
            del t.approvals[tuid]
        else:  # a closing event without tuid: close the approval for the same tool and input
            for k, a in list(t.approvals.items()):
                if a.tool == rec.get("tool") and (k.startswith("pr:") or not tuid):
                    del t.approvals[k]
                    break
        return [NotWaiting()]

    def _on_PostToolUse(self, rec):
        return self._close(rec, "ok")

    def _on_PostToolUseFailure(self, rec):
        return self._close(rec, "fail")

    def _on_PermissionDenied(self, rec):
        t = self._turn_for(rec)
        out = self._close(rec, "refused")
        if not self._find_step(rec.get("tuid")):
            t.steps.append(Step(tool=rec.get("tool", ""), input=rec.get("input", ""), tuid=rec.get("tuid"),
                                ts=rec.get("ts", 0), status="refused"))
        return out

    def _on_Notification(self, rec):
        nt = rec.get("nt")
        if nt in WAITING_NOTIFICATIONS:
            what = WAITING_NOTIFICATIONS[nt]
            if rec.get("msg"):
                what += f" ({rec['msg']})"
            return [Waiting(what)]
        if nt == "quota_auto_resume_fired":
            return [Notice("usage", "▶️ Continued after the usage limit.")]
        if nt == "quota_auto_resume_stale":
            return [Notice("usage", "⏸ The usage limit has reset, but Claude Code waits for you: "
                                    "press Enter in the terminal.")]
        if nt == "quota_auto_resume_disabled":
            return [Notice("usage", "⏸ Claude Code stopped waiting for the usage limit and won't continue "
                                    "by itself. Send a message when you want it to go on.")]
        return []  # permission_prompt (the plugin relays approvals), idle_prompt (normal), others

    def _end(self, rec) -> list:
        pid = self.turn.pid if self.turn else rec.get("pid")
        self.turn = None
        return [NotWaiting(), TurnEnded(pid)]

    def _on_Stop(self, rec):
        if rec.get("agent"):
            return []
        if rec.get("reply") == "nudge":
            if self.turn:
                self.turn.nudged = True
            return []
        out = []
        if rec.get("reply") == "missing":
            out.append(Notice("fallback", "📝 Claude finished without replying on Discord. Its last message:\n"
                                          + (rec.get("last") or "(empty)")))
        return out + self._end(rec)

    def _on_StopFailure(self, rec):
        err = rec.get("err") or "unknown"
        last = rec.get("last") or rec.get("msg") or ""
        if err == "rate_limit":
            text = f"⏸ Usage limit reached. {last}".strip()
        else:
            text = f"⚠️ The turn failed: {err}. {last}".strip()
        return [Notice("failure", text)] + self._end(rec)
