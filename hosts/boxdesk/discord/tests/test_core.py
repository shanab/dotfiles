"""The companion against a fake hc, a fake Discord sender and a fake session runner, fed through the
real hook logic (hookrec.run) so spool lines are what the hook writes."""
import json
import os

import pytest
from discord_support import CHANNEL, Clock, FakeHerdr, FakeRunner, FakeSender, ev, live_term, run

from boxdesk_discord import hookrec
from boxdesk_discord.core import Companion

REPLY = hookrec.PLUGIN + "reply"


@pytest.fixture
def setup(cfg):
    clock, herdr, sender, runner = Clock(), FakeHerdr(), FakeSender(), FakeRunner()
    plugin = {"up": True}
    core = Companion(cfg, herdr, sender, runner, clock=clock, plugin_check=lambda pid: plugin["up"])
    spool = os.path.join(cfg.state, "spool.jsonl")
    os.makedirs(cfg.state, exist_ok=True)
    open(spool, "a").close()
    run(core.tick_spool())  # first start: position at the end

    def hook(*events):
        for e in events:
            hookrec.run(json.dumps(e), spool, now_ms=int(clock.t * 1000))
        run(core.tick_spool())

    return core, clock, herdr, sender, runner, plugin, hook


def texts(sender):
    return [p[0] for p in sender.posts]


def test_should_post_fallback_when_discord_turn_ends_silent_after_nudge(setup):
    core, clock, herdr, sender, runner, plugin, hook = setup
    hook(ev("SessionStart", source="startup"), ev("UserPromptSubmit", prompt=CHANNEL + "hi", prompt_id="p1"),
         ev("Stop", prompt_id="p1", last_assistant_message="391"))
    assert sender.posts == []  # nudged: the turn goes on
    hook(ev("Stop", prompt_id="p1", stop_hook_active=True, last_assistant_message="391"))
    assert texts(sender) == ["📝 Claude finished without replying on Discord. Its last message:\n391"]


def test_should_stay_quiet_when_claude_replied(setup):
    core, clock, herdr, sender, runner, plugin, hook = setup
    hook(ev("UserPromptSubmit", prompt=CHANNEL + "hi", prompt_id="p1"),
         ev("PreToolUse", prompt_id="p1", tool_name=REPLY, tool_use_id="t", tool_input={"text": "hey"}),
         ev("Stop", prompt_id="p1"))
    assert sender.posts == []


def test_should_post_failure_when_turn_fails(setup):
    core, clock, herdr, sender, runner, plugin, hook = setup
    hook(ev("UserPromptSubmit", prompt=CHANNEL + "hi", prompt_id="p1"),
         ev("StopFailure", prompt_id="p1", error="server_error", last_assistant_message="API Error: overloaded"))
    assert texts(sender) == ["⚠️ The turn failed: server_error. API Error: overloaded"]


def test_should_post_waiting_with_screen_then_resolve_when_dialog_notification(setup):
    core, clock, herdr, sender, runner, plugin, hook = setup
    herdr.screen = "Allow server x?\nDISCORD_BOT_TOKEN=abc\n"
    hook(ev("UserPromptSubmit", prompt=CHANNEL + "hi", prompt_id="p1"),
         ev("Notification", prompt_id="p1", notification_type="elicitation_dialog", message="x wants input"))
    text, buttons = sender.posts[0]
    assert text.startswith("⏳ boxdesk is waiting in the terminal: an MCP server's form (x wants input)")
    assert "Allow server x?" in text and "abc" not in text
    assert buttons == [("bw:screen", "Show screen"), ("bw:stop", "Stop turn")]
    hook(ev("PreToolUse", prompt_id="p1", tool_name="Bash", tool_use_id="t", tool_input={"command": "ls"}))
    assert sender.edits[0][0] == [["dm", "1"]] and sender.edits[0][1].startswith("↪️ No longer waiting")


def test_should_post_waiting_when_blocked_20s_without_relayed_approval(setup):
    core, clock, herdr, sender, runner, plugin, hook = setup
    herdr.term = live_term(state="blocked", msg="trust this folder?")
    run(core.tick_herdr())
    clock.t += 19
    run(core.tick_herdr())
    assert sender.posts == []
    clock.t += 2
    run(core.tick_herdr())
    assert "trust this folder?" in texts(sender)[0]
    run(core.tick_herdr())
    assert len(sender.posts) == 1  # once
    herdr.term = live_term(state="working")
    run(core.tick_herdr())
    assert sender.edits[-1][1].startswith("↪️ No longer waiting")


def test_should_not_post_when_blocked_on_an_approval_the_plugin_relays(setup):
    core, clock, herdr, sender, runner, plugin, hook = setup
    hook(ev("UserPromptSubmit", prompt=CHANNEL + "x", prompt_id="p1"),
         ev("PreToolUse", prompt_id="p1", tool_name="Bash", tool_use_id="t", tool_input={"command": "sudo -n true"}),
         ev("PermissionRequest", prompt_id="p1", tool_name="Bash", tool_input={"command": "sudo -n true"}))
    herdr.term = live_term(state="blocked", msg="approve Bash: sudo -n true")
    for _ in range(10):
        run(core.tick_herdr())
        clock.t += 5
    assert sender.posts == []


def test_should_post_relay_down_when_approval_open_and_plugin_gone(setup):
    core, clock, herdr, sender, runner, plugin, hook = setup
    hook(ev("UserPromptSubmit", prompt=CHANNEL + "x", prompt_id="p1"),
         ev("PreToolUse", prompt_id="p1", tool_name="Bash", tool_use_id="t", tool_input={"command": "sudo -n true"}),
         ev("PermissionRequest", prompt_id="p1", tool_name="Bash", tool_input={"command": "sudo -n true"}))
    plugin["up"] = False
    herdr.term = live_term(state="blocked")
    clock.t += 31
    run(core.tick_herdr())
    assert "the Discord relay is down" in texts(sender)[0] and "sudo -n true" in texts(sender)[0]


def test_should_do_nothing_proactive_when_terminal_not_from_discord_session(setup):
    core, clock, herdr, sender, runner, plugin, hook = setup
    herdr.term = live_term(label=False, state="blocked", msg="approve Bash: x")
    for _ in range(10):
        run(core.tick_herdr())
        run(core.tick_watchdog())
        clock.t += 15
    assert sender.posts == [] and runner.calls == [] and run(core.active()) is False


def test_should_restart_with_resume_and_confirm_when_session_dies(setup):
    core, clock, herdr, sender, runner, plugin, hook = setup
    hook(ev("SessionStart", source="startup"))
    run(core.tick_watchdog())
    herdr.term = live_term(fg="zsh")
    for _ in range(4):
        clock.t += 15
        run(core.tick_watchdog())
    assert runner.calls == [core.tracker.session_id]
    assert texts(sender) == ["♻️ Restarting the Discord session: the session stopped."]
    hook(ev("SessionStart", source="resume"))
    assert texts(sender)[-1] == "✅ Back, conversation resumed."


def test_should_resume_session_started_before_companion_when_session_dies(cfg):
    # boxdesk 2026-12-16: the companion was installed while dormant, the session started, then the
    # companion's first read began at the end of the spool and never learned the session id.
    clock, herdr, sender, runner = Clock(), FakeHerdr(), FakeSender(), FakeRunner()
    spool = os.path.join(cfg.state, "spool.jsonl")
    os.makedirs(cfg.state, exist_ok=True)
    hookrec.run(json.dumps(ev("SessionStart", source="startup")), spool, now_ms=int(clock.t * 1000))
    core = Companion(cfg, herdr, sender, runner, clock=clock, plugin_check=lambda pid: True)
    run(core.tick_spool())
    assert core.tracker.session_id and sender.posts == []
    run(core.tick_watchdog())
    herdr.term = live_term(fg="zsh")
    for _ in range(4):
        clock.t += 15
        run(core.tick_watchdog())
    assert runner.calls == [core.tracker.session_id]


def test_should_queue_posts_when_discord_down_and_send_later(setup):
    core, clock, herdr, sender, runner, plugin, hook = setup
    sender.fail = True
    hook(ev("UserPromptSubmit", prompt=CHANNEL + "x", prompt_id="p1"), ev("StopFailure", prompt_id="p1", error="unknown"))
    assert sender.posts == [] and len(core.st.outbox) == 1
    sender.fail = False
    run(core.tick_spool())
    assert len(sender.posts) == 1 and core.st.outbox == []


def test_should_keep_position_and_turn_when_companion_restarts(setup, cfg):
    core, clock, herdr, sender, runner, plugin, hook = setup
    hook(ev("SessionStart", source="startup"), ev("UserPromptSubmit", prompt=CHANNEL + "x", prompt_id="p1"))
    again = Companion(cfg, herdr, sender, runner, clock=clock, plugin_check=lambda pid: True)
    assert again.tracker.turn.pid == "p1" and again.reader.pos == core.reader.pos
    assert oct(os.stat(os.path.join(cfg.state, "state.json")).st_mode & 0o777) == "0o600"


def test_status_should_show_turn_steps_and_approval(setup):
    core, clock, herdr, sender, runner, plugin, hook = setup
    hook(ev("SessionStart", source="startup"), ev("UserPromptSubmit", prompt=CHANNEL + "x", prompt_id="p1"),
         ev("PreToolUse", prompt_id="p1", tool_name="Bash", tool_use_id="t", tool_input={"command": "sudo -n true"}),
         ev("PermissionRequest", prompt_id="p1", tool_name="Bash", tool_input={"command": "sudo -n true"}))
    clock.t += 80
    s = run(core.status_text("2.1.331"))
    assert "Terminal `discord`: live · claude · agent idle" in s
    assert "Turn: 1m 20s, from Discord" in s and "🔐 Waiting for your approval: Bash `sudo -n true`" in s
    assert "• Bash `sudo -n true` …" in s and "Claude Code 2.1.331" in s and "mode auto" in s


def test_status_should_say_when_terminal_missing(setup):
    core, clock, herdr, sender, runner, plugin, hook = setup
    herdr.term = {}
    assert "Terminal `discord`: missing" in run(core.status_text())


def test_screen_should_be_redacted_limited_and_fit_discord(setup):
    core, clock, herdr, sender, runner, plugin, hook = setup
    herdr.screen = "\n".join(f"row {i} " + "x" * 60 for i in range(100)) + "\nGH_TOKEN=secret\n\n\n"
    out = run(core.screen_text(60))
    assert out.startswith("```\n") and out.endswith("\n```") and len(out) <= 2000
    assert "secret" not in out and "GH_TOKEN=[redacted]" in out and "row 99" in out


def test_stop_should_interrupt_and_report(setup):
    core, clock, herdr, sender, runner, plugin, hook = setup
    assert run(core.stop_turn()) == "Pressed esc (stopped). Agent now: idle."
    assert ("interrupt", "discord") in herdr.calls
