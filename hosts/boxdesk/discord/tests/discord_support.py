"""Shared helpers for the companion's tests (a unique module name, so bx-voice's tests/voice can have its own conftest)."""
import asyncio
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

SID = "9dbccec0-2c0a-4b3a-aa98-081402022431"
CHANNEL = '<channel source="plugin:discord:discord" chat_id="111" message_id="222" user="ahmed" user_id="42" ts="t">'


def ev(name, **kw):
    """A Claude Code hook event, as the hook receives it on stdin."""
    base = {"session_id": SID, "hook_event_name": name, "cwd": "/home/u/src", "permission_mode": "auto",
            "transcript_path": "/x.jsonl"}
    base.update(kw)
    return base


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class FakeHerdr:
    """Same methods as herdr.Herdr; records calls."""

    def __init__(self, term=None, screen="line 1\nline 2\n"):
        self.term = term if term is not None else live_term()
        self.screen = screen
        self.calls = []

    async def get(self, terminal):
        self.calls.append(("get", terminal))
        return self.term

    async def read(self, terminal):
        self.calls.append(("read", terminal))
        return self.screen

    async def interrupt(self, terminal):
        self.calls.append(("interrupt", terminal))
        return {"key": "esc", "outcome": "stopped"}


class FakeSender:
    def __init__(self):
        self.posts = []
        self.edits = []
        self.fail = False
        self.n = 0

    async def post(self, text, buttons=None):
        if self.fail:
            raise ConnectionError("down")
        self.n += 1
        self.posts.append((text, buttons))
        return [["dm", str(self.n)]]

    async def edit(self, refs, text, buttons=None):
        self.edits.append((refs, text, buttons))


class FakeRunner:
    def __init__(self, code=0):
        self.calls = []
        self.code = code

    async def restart(self, resume):
        self.calls.append(resume)
        return self.code, "ok"


def live_term(label=True, state="idle", fg="claude", msg=None):
    t = {"state": "live", "pid": 4242, "foreground": {"name": fg}, "labels": {},
         "status": {"app": "claude-code", "state": state}}
    if msg:
        t["status"]["msg"] = msg
    if label:
        t["labels"] = {"boxdesk.launcher": "discord-session"}
    return t


def run(coro):
    return asyncio.run(coro)

