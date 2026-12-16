import json
import os
import subprocess
import sys

import pytest
from discord_support import CHANNEL, ROOT, SID, ev

from boxdesk_discord import hookrec as h

HOOK = os.path.join(ROOT, "hook", "boxdesk-discord-hook")
REPLY = h.PLUGIN + "reply"


def spool(tmp_path):
    return str(tmp_path / "state" / "spool.jsonl")


def lines(path):
    with open(path) as f:
        return [json.loads(x) for x in f]


def feed(path, *events):
    """Run the hook logic for each event; return what the last one printed."""
    out = ""
    for i, e in enumerate(events):
        out = h.run(json.dumps(e), path, now_ms=1000 + i)
    return out


# -- records


def test_should_mark_discord_origin_and_ids_when_prompt_is_channel_tag():
    r = h.build(ev("UserPromptSubmit", prompt=CHANNEL + "\nhi\n</channel>", prompt_id="p1"), 5)
    assert r["origin"] == "discord" and r["chat"] == "111" and r["mid"] == "222" and r["user"] == "42"
    assert "prompt" not in r and r["pid"] == "p1" and r["ts"] == 5


def test_should_mark_other_origin_when_prompt_typed_in_terminal():
    assert h.build(ev("UserPromptSubmit", prompt="hello"))["origin"] == "other"


@pytest.mark.parametrize("tool,inp,want", [
    ("Bash", {"command": "git status\nsecond line"}, "git status"),
    ("Bash", {"command": "x" * 200}, "x" * 119 + "…"),
    ("Read", {"file_path": "/home/u/src/a/b.py"}, "a/b.py"),
    ("Grep", {"pattern": "def main"}, "def main"),
    ("WebFetch", {"url": "https://docs.example.com/a?b=c"}, "docs.example.com"),
    ("Task", {"description": "look around"}, "look around"),
    (REPLY, {"chat_id": "1", "text": "on it\nmore"}, "on it more"),
    (h.PLUGIN + "fetch_messages", {"channel": "1"}, ""),
    ("mcp__x__y", {"query": "q"}, "q"),
])
def test_should_summarize_input_when_tool_called(tool, inp, want):
    assert h.summarize(tool, inp, "/home/u/src") == want


def test_should_redact_secret_when_in_bash_summary():
    r = h.build(ev("PreToolUse", tool_name="Bash", tool_use_id="t1", tool_input={"command": "export GH_TOKEN=abc"}))
    assert "abc" not in r["input"] and r["tuid"] == "t1" and len(r["ih"]) == 12


def test_should_keep_notification_stop_and_failure_fields():
    n = h.build(ev("Notification", notification_type="elicitation_dialog", message="fill the form"))
    assert n["nt"] == "elicitation_dialog" and n["msg"] == "fill the form"
    s = h.build(ev("Stop", last_assistant_message="y" * 3000, stop_hook_active=True))
    assert len(s["last"]) == 1800 and s["sha"] is True
    f = h.build(ev("StopFailure", error="rate_limit", error_details="429", last_assistant_message="API Error"))
    assert (f["err"], f["msg"], f["last"]) == ("rate_limit", "429", "API Error")
    assert h.build(ev("SessionStart", source="resume"))["src"] == "resume"
    assert h.build(ev("SessionEnd", reason="other"))["src"] == "other"


# -- the reply guarantee


def turn(*tools, origin="discord"):
    recs = [{"ev": "UserPromptSubmit", "origin": origin}]
    return recs + [{"ev": "PreToolUse", "tool": t} for t in tools]


@pytest.mark.parametrize("tools,origin,active,want", [
    ((), "other", False, "n/a"),
    (("Bash",), "other", False, "n/a"),
    ((REPLY,), "discord", False, "ok"),
    (("ToolSearch", REPLY), "discord", False, "ok"),
    (("Bash", REPLY), "discord", False, "ok"),
    ((REPLY, "Bash"), "discord", False, "nudge"),  # "on it", work, silence
    (("Bash",), "discord", False, "nudge"),
    ((), "discord", False, "nudge"),
    ((h.PLUGIN + "react",), "discord", False, "nudge"),  # a reaction isn't an answer
    (("Bash",), "discord", True, "missing"),
    ((REPLY, "Read", REPLY), "discord", True, "ok"),
])
def test_reply_verdict(tools, origin, active, want):
    assert h.reply_verdict(turn(*tools, origin=origin), active) == want


def test_should_print_nudge_when_discord_turn_ends_without_reply(tmp_path):
    p = spool(tmp_path)
    out = feed(p, ev("UserPromptSubmit", prompt=CHANNEL + "hi", prompt_id="p1"),
               ev("PreToolUse", prompt_id="p1", tool_name="Bash", tool_use_id="t", tool_input={"command": "ls"}),
               ev("Stop", prompt_id="p1", stop_hook_active=False))
    assert json.loads(out)["hookSpecificOutput"] == {"hookEventName": "Stop", "additionalContext": h.NUDGE}
    assert lines(p)[-1]["reply"] == "nudge"


def test_should_print_nothing_when_reply_came_last(tmp_path):
    p = spool(tmp_path)
    out = feed(p, ev("UserPromptSubmit", prompt=CHANNEL + "hi", prompt_id="p1"),
               ev("PreToolUse", prompt_id="p1", tool_name=REPLY, tool_use_id="t", tool_input={"text": "done"}),
               ev("Stop", prompt_id="p1"))
    assert out == "" and lines(p)[-1]["reply"] == "ok"


def test_should_record_missing_when_nudged_turn_still_silent(tmp_path):
    p = spool(tmp_path)
    out = feed(p, ev("UserPromptSubmit", prompt=CHANNEL + "hi", prompt_id="p1"),
               ev("Stop", prompt_id="p1"), ev("Stop", prompt_id="p1", stop_hook_active=True))
    assert out == "" and [r["reply"] for r in lines(p) if r["ev"] == "Stop"] == ["nudge", "missing"]


def test_should_use_records_since_last_stop_when_no_prompt_id(tmp_path):
    p = spool(tmp_path)
    feed(p, ev("UserPromptSubmit", prompt=CHANNEL + "a"), ev("Stop"),
         ev("UserPromptSubmit", prompt="typed"))
    assert feed(p, ev("Stop")) == ""  # the second turn is not from Discord


def test_should_ignore_other_sessions_when_deciding(tmp_path):
    p = spool(tmp_path)
    feed(p, ev("UserPromptSubmit", prompt=CHANNEL + "a", prompt_id="p1"),
         ev("PreToolUse", session_id="other", prompt_id="p1", tool_name=REPLY, tool_use_id="t", tool_input={}))
    assert "additionalContext" in feed(p, ev("Stop", prompt_id="p1"))


# -- the spool file


def test_should_rotate_when_spool_too_big(tmp_path):
    p = spool(tmp_path)
    for i in range(5):
        h.append(p, {"ev": "x", "i": i}, max_bytes=40)
    assert os.path.exists(p + ".1") and len(lines(p)) < 5
    assert oct(os.stat(p).st_mode & 0o777) == "0o600"
    assert oct(os.stat(os.path.dirname(p)).st_mode & 0o777) == "0o700"
    assert oct(os.stat(os.path.join(os.path.dirname(p), "spool.lock")).st_mode & 0o777) == "0o600"


def test_should_drop_event_when_lock_held(tmp_path):
    import fcntl

    p = spool(tmp_path)
    h.append(p, {"ev": "first"})
    with open(os.path.join(os.path.dirname(p), "spool.lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert h.append(p, {"ev": "dropped"}, wait_s=0.1) is False
    assert [r["ev"] for r in lines(p)] == ["first"]


# -- the script


def hook(stdin, tmp_path):
    env = dict(os.environ, BOXDESK_DISCORD_STATE=str(tmp_path / "state"))
    return subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True, text=True, env=env, timeout=10)


def test_script_should_exit_0_silently_when_input_is_garbage(tmp_path):
    r = hook("not json", tmp_path)
    assert r.returncode == 0 and r.stdout == ""


def test_script_should_append_line_and_print_nothing_when_tool_event(tmp_path):
    r = hook(json.dumps(ev("PreToolUse", tool_name="Bash", tool_use_id="t", tool_input={"command": "ls"})), tmp_path)
    assert r.returncode == 0 and r.stdout == ""
    rec = lines(spool(tmp_path))[0]
    assert (rec["ev"], rec["tool"], rec["input"], rec["sid"]) == ("PreToolUse", "Bash", "ls", SID)
