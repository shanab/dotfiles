from discord_support import SID

from boxdesk_discord import turns as t
from boxdesk_discord.hookrec import PLUGIN


def rec(ev, **kw):
    return {"v": 1, "ts": kw.pop("ts", 1000), "ev": ev, "sid": kw.pop("sid", SID), "pid": kw.pop("pid", "p1"), **kw}


def kinds(actions):
    return [type(a).__name__ for a in actions]


def started(tr=None):
    tr = tr or t.Tracker()
    tr.feed(rec("SessionStart", src="startup", pid=None))
    tr.feed(rec("UserPromptSubmit", origin="discord", chat="111", mid="222", ts=1000))
    return tr


def test_should_start_turn_with_origin_when_prompt_submitted():
    tr = started()
    assert tr.turn.origin == "discord" and tr.turn.chat == "111" and tr.turn.start == 1000


def test_should_add_steps_but_not_replies_or_toolsearch():
    tr = started()
    tr.feed(rec("PreToolUse", tool="ToolSearch", tuid="a"))
    tr.feed(rec("PreToolUse", tool=PLUGIN + "reply", tuid="b", ts=2000))
    tr.feed(rec("PreToolUse", tool="Bash", tuid="c", input="ls"))
    assert [s.tool for s in tr.turn.steps] == ["Bash"] and tr.turn.replied == 2000


def test_should_open_and_close_approval_when_permission_requested():
    tr = started()
    tr.feed(rec("PreToolUse", tool="Bash", tuid="c", ih="h1", input="sudo -n true"))
    tr.feed(rec("PermissionRequest", tool="Bash", ih="h1", input="sudo -n true"))
    assert [a.tuid for a in tr.open_approvals()] == ["c"]
    tr.feed(rec("PostToolUse", tool="Bash", tuid="c"))
    assert tr.open_approvals() == [] and tr.turn.steps[0].status == "ok"


def test_should_close_approval_and_mark_failed_when_tool_fails():
    tr = started()
    tr.feed(rec("PreToolUse", tool="Bash", tuid="c", ih="h1"))
    tr.feed(rec("PermissionRequest", tool="Bash", ih="h1"))
    tr.feed(rec("PostToolUseFailure", tool="Bash", tuid="c", err="denied"))
    assert tr.open_approvals() == [] and tr.turn.steps[0].status == "fail"


def test_should_record_refusal_when_auto_mode_denies():
    tr = started()
    tr.feed(rec("PreToolUse", tool="Bash", tuid="c", input="rm -rf x"))
    tr.feed(rec("PermissionDenied", tool="Bash", tuid="c"))
    assert tr.turn.steps[0].status == "refused"


def test_should_ask_for_waiting_notice_when_dialog_notification():
    tr = started()
    out = tr.feed(rec("Notification", nt="elicitation_dialog", msg="server x"))
    assert isinstance(out[0], t.Waiting) and "server x" in out[0].what


def test_should_ignore_permission_and_idle_notifications():
    tr = started()
    assert tr.feed(rec("Notification", nt="permission_prompt")) == []
    assert tr.feed(rec("Notification", nt="idle_prompt")) == []


def test_should_post_usage_notices_when_quota_notifications():
    tr = started()
    for nt, word in (("quota_auto_resume_fired", "Continued"), ("quota_auto_resume_stale", "Enter"),
                     ("quota_auto_resume_disabled", "won't continue")):
        out = tr.feed(rec("Notification", nt=nt))
        assert out[0].kind == "usage" and word in out[0].text


def test_should_keep_turn_when_stop_nudged():
    tr = started()
    assert tr.feed(rec("Stop", reply="nudge")) == []
    assert tr.turn and tr.turn.nudged


def test_should_post_fallback_and_end_turn_when_reply_missing():
    tr = started()
    out = tr.feed(rec("Stop", reply="missing", last="the answer is 391"))
    assert kinds(out) == ["Notice", "NotWaiting", "TurnEnded"]
    assert out[0].kind == "fallback" and "391" in out[0].text and tr.turn is None


def test_should_end_quietly_when_reply_ok():
    assert kinds(started().feed(rec("Stop", reply="ok"))) == ["NotWaiting", "TurnEnded"]


def test_should_post_failure_when_stop_failure():
    out = started().feed(rec("StopFailure", err="server_error", last="API Error: 529"))
    assert out[0].kind == "failure" and "server_error" in out[0].text and "529" in out[0].text
    out = started().feed(rec("StopFailure", err="rate_limit", last="limit"))
    assert "Usage limit" in out[0].text


def test_should_ignore_events_of_another_session():
    tr = started()
    assert tr.feed(rec("Stop", sid="other", reply="missing")) == []
    assert tr.turn is not None


def test_should_start_turn_when_tool_use_has_new_prompt_id():
    tr = started()
    tr.feed(rec("PreToolUse", pid="p2", tool="Read", tuid="x"))
    assert tr.turn.pid == "p2" and tr.turn.origin == "other"


def test_should_survive_save_and_load():
    tr = started()
    tr.feed(rec("PreToolUse", tool="Bash", tuid="c", ih="h"))
    tr.feed(rec("PermissionRequest", tool="Bash", ih="h"))
    again = t.Tracker(tr.to_json())
    assert again.session_id == SID and again.open_approvals()[0].tuid == "c" and again.turn.steps[0].tool == "Bash"
