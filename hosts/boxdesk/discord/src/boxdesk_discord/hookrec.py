"""What the hook does: one spool line per Claude Code hook event, and the reply guarantee on Stop.

Stdlib only. `hook/boxdesk-discord-hook` calls run(); the companion imports the constants and
reads the lines. Spec: docs/discord-companion-spec.md, section 6.
"""
import fcntl
import hashlib
import json
import os
import re
import time
from urllib.parse import urlparse

from .redact import cut, redact

VERSION = 1
MAX_SPOOL = 5 * 1024 * 1024
TAIL = 1024 * 1024

PLUGIN = "mcp__plugin_discord_discord__"
REPLY_TOOLS = {PLUGIN + "reply", PLUGIN + "edit_message"}
# Not work: loading the deferred plugin tools, and the plugin's own tools (react, fetch...)
IGNORED_TOOLS = {"ToolSearch"}
CHANNEL_TAG = re.compile(r'^\s*<channel source="plugin:discord:discord"([^>]*)>')
_ATTR = re.compile(r'(\w+)="([^"]*)"')

NUDGE = (
    "This turn started from Ahmed's Discord message and he hasn't seen your result. He reads Discord, "
    "not this terminal. Send it now with the Discord reply tool to the same chat, short, then stop."
)


def state_dir() -> str:
    return os.environ.get("BOXDESK_DISCORD_STATE") or os.path.expanduser("~/.local/state/boxdesk-discord")


def spool_path() -> str:
    return os.path.join(state_dir(), "spool.jsonl")


def is_reply(tool: str | None) -> bool:
    return tool in REPLY_TOOLS


def is_step(tool: str | None) -> bool:
    """A tool call that counts as work (shown as a step, needs a reply after it)."""
    return bool(tool) and tool not in IGNORED_TOOLS and not tool.startswith(PLUGIN)


def channel_attrs(prompt: str | None) -> dict | None:
    """The attributes of the plugin's channel tag, or None when the prompt isn't a Discord message."""
    m = CHANNEL_TAG.match(prompt or "")
    return dict(_ATTR.findall(m.group(1))) if m else None


def input_hash(inp) -> str:
    raw = json.dumps(inp, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()[:12]


def _path(p: str, cwd: str | None) -> str:
    if cwd and p.startswith(cwd.rstrip("/") + "/"):
        return p[len(cwd.rstrip("/")) + 1 :]
    home = os.path.expanduser("~")
    return "~" + p[len(home) :] if p.startswith(home + "/") else p


def summarize(tool: str | None, inp, cwd: str | None = None) -> str:
    """A short, redacted summary of a tool call's input (never the full input)."""
    if not isinstance(inp, dict):
        return ""
    s = ""
    if tool == "Bash":
        s = cut((inp.get("command") or "").strip().splitlines()[0] if inp.get("command") else "", 120)
    elif tool in ("Read", "Write", "Edit", "MultiEdit", "NotebookEdit", "NotebookRead"):
        s = _path(inp.get("file_path") or inp.get("notebook_path") or "", cwd)
    elif tool in ("Grep", "Glob"):
        s = cut(inp.get("pattern") or "", 60)
    elif tool == "WebFetch":
        s = urlparse(inp.get("url") or "").hostname or ""
    elif tool == "WebSearch":
        s = cut(inp.get("query") or "", 60)
    elif tool in ("Task", "Agent"):
        s = cut(inp.get("description") or "", 60)
    elif tool in REPLY_TOOLS:
        s = cut((inp.get("text") or "").replace("\n", " "), 60)
    elif tool == PLUGIN + "react":
        s = inp.get("emoji") or ""
    elif tool and tool.startswith(PLUGIN):
        s = ""
    else:
        for key in ("command", "file_path", "path", "pattern", "query", "description"):
            if isinstance(inp.get(key), str):
                s = cut(inp[key].replace("\n", " "), 60)
                break
    return redact(s)


def build(ev: dict, now_ms: int | None = None) -> dict:
    """One spool record. Keys with no value are left out."""
    name = ev.get("hook_event_name")
    tool = ev.get("tool_name")
    rec = {
        "v": VERSION,
        "ts": now_ms if now_ms is not None else int(time.time() * 1000),
        "ev": name,
        "sid": ev.get("session_id"),
        "pid": ev.get("prompt_id"),
        "agent": ev.get("agent_id"),
        "mode": ev.get("permission_mode"),
    }
    if tool:
        rec["tool"] = tool
        rec["tuid"] = ev.get("tool_use_id")
        if "tool_input" in ev:
            rec["ih"] = input_hash(ev.get("tool_input"))
            rec["input"] = summarize(tool, ev.get("tool_input"), ev.get("cwd"))
    if name == "UserPromptSubmit":
        attrs = channel_attrs(ev.get("prompt"))
        rec["origin"] = "discord" if attrs is not None else "other"
        if attrs:
            rec["chat"] = attrs.get("chat_id")
            rec["mid"] = attrs.get("message_id")
            rec["user"] = attrs.get("user_id")
    elif name == "Notification":
        rec["nt"] = ev.get("notification_type")
        rec["msg"] = cut(redact(ev.get("message")), 200)
    elif name == "PostToolUseFailure":
        rec["err"] = cut(redact(str(ev.get("error") or "")), 200)
        if ev.get("is_interrupt"):
            rec["interrupt"] = True
    elif name == "PermissionDenied":
        rec["err"] = cut(redact(str(ev.get("reason") or ev.get("error") or "")), 200)
    elif name in ("Stop", "StopFailure"):
        rec["last"] = cut(redact(ev.get("last_assistant_message")), 1800)
        if name == "Stop":
            rec["sha"] = bool(ev.get("stop_hook_active"))
        else:
            rec["err"] = ev.get("error")
            rec["msg"] = cut(redact(str(ev.get("error_details") or "")), 200)
    elif name == "SessionStart":
        rec["src"] = ev.get("source")
    elif name == "SessionEnd":
        rec["src"] = ev.get("reason")
    return {k: v for k, v in rec.items() if v not in (None, "")}


def turn_of(records: list[dict], sid: str | None, pid: str | None) -> list[dict]:
    """The records of one turn: same session and prompt_id; without a prompt_id, those since the
    session's previous Stop or StopFailure."""
    mine = [r for r in records if r.get("sid") == sid]
    if pid:
        return [r for r in mine if r.get("pid") == pid]
    out: list[dict] = []
    for r in mine:
        if r.get("ev") in ("Stop", "StopFailure") and r.get("reply") != "nudge":
            out = []
        elif r.get("ev") == "UserPromptSubmit":
            out = [r]
        else:
            out.append(r)
    return out


def reply_verdict(turn: list[dict], stop_hook_active: bool) -> str:
    """n/a: not a Discord turn. ok: a reply came after the last work.
    nudge: tell Claude to reply. missing: it was nudged and still didn't reply."""
    origin = next((r.get("origin") for r in turn if r.get("ev") == "UserPromptSubmit"), None)
    if origin != "discord":
        return "n/a"
    last_reply = last_work = -1
    for i, r in enumerate(turn):
        if r.get("ev") != "PreToolUse":
            continue
        if is_reply(r.get("tool")):
            last_reply = i
        elif is_step(r.get("tool")):
            last_work = i
    if last_reply > last_work:
        return "ok"
    return "missing" if stop_hook_active else "nudge"


def read_tail(path: str, limit: int = TAIL) -> list[dict]:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - limit))
            data = f.read()
    except OSError:
        return []
    lines = data.split(b"\n")
    if size > limit:
        lines = lines[1:]  # the first one is probably cut
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def append(path: str, rec: dict, max_bytes: int = MAX_SPOOL, wait_s: float = 1.0) -> bool:
    """Append one line under a lock (spool.lock), rotating to .1 past max_bytes. False if the lock
    wasn't free within wait_s: the event is dropped rather than slowing Claude down."""
    d = os.path.dirname(path)
    os.makedirs(d, mode=0o700, exist_ok=True)
    with os.fdopen(os.open(os.path.join(d, "spool.lock"), os.O_WRONLY | os.O_CREAT, 0o600), "w") as lock:
        deadline = time.monotonic() + wait_s
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    return False
                time.sleep(0.02)
        try:
            if os.path.exists(path) and os.path.getsize(path) > max_bytes:
                os.replace(path, path + ".1")
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a") as f:
                f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
    return True


def run(stdin_text: str, path: str | None = None, now_ms: int | None = None) -> str:
    """Handle one hook event. Returns what the hook prints: empty, except the nudge on Stop."""
    path = path or spool_path()
    ev = json.loads(stdin_text)
    rec = build(ev, now_ms)
    out = ""
    if rec.get("ev") == "Stop":
        turn = turn_of(read_tail(path), rec.get("sid"), rec.get("pid"))
        rec["reply"] = reply_verdict(turn, bool(rec.get("sha")))
        if rec["reply"] == "nudge":
            out = json.dumps({"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": NUDGE}})
    append(path, rec)
    return out
