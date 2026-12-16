from discord_support import live_term

from boxdesk_discord.config import Timing
from boxdesk_discord.watchdog import Observation, WatchState, check, manual_restart, session_started

LABEL = "boxdesk.launcher=discord-session"
T = Timing()


def obs(now, term=None, plugin=True, stopped=False):
    return Observation(now=now, term=live_term() if term is None else term, plugin=plugin, stopped=stopped)


def run_until(st, start, end, **kw):
    """Check every 15 s; return the decisions that weren't 'none'."""
    out, now = [], start
    while now <= end:
        d = check(obs(now, **kw), st, LABEL, T)
        if d.action != "none":
            out.append((now, d.action, d.reason))
        now += 15
    return out


def test_should_do_nothing_when_healthy():
    assert run_until(WatchState(), 0, 600) == []


def test_should_never_act_when_terminal_not_started_by_discord_session():
    st = WatchState()
    assert run_until(st, 0, 600, term=live_term(label=False, fg="zsh")) == []
    assert run_until(st, 0, 600, term={}) == []  # missing, and never managed
    assert st.managed is False


def test_should_restart_after_30s_when_claude_gone():
    st = WatchState()
    check(obs(0), st, LABEL, T)
    out = run_until(st, 15, 120, term=live_term(fg="zsh"))
    assert out[0] == (45, "restart", "the session stopped")


def test_should_restart_when_terminal_missing_after_it_was_managed():
    st = WatchState()
    check(obs(0), st, LABEL, T)
    assert run_until(st, 15, 60, term={})[0][1] == "restart"


def test_should_restart_after_60s_when_plugin_gone():
    st = WatchState()
    out = run_until(st, 0, 120, plugin=False)
    assert out[0] == (60, "restart", "the Discord plugin stopped")


def test_should_not_act_when_stopped_on_purpose():
    st = WatchState()
    check(obs(0), st, LABEL, T)
    assert run_until(st, 15, 600, term={}, stopped=True) == []


def test_should_report_not_back_when_no_session_start_within_90s():
    st = WatchState()
    check(obs(0), st, LABEL, T)
    out = run_until(st, 15, 200, term=live_term(fg="zsh"))
    assert [a for _, a, _ in out[:2]] == ["restart", "not_back"]
    assert out[1][0] - out[0][0] > T.back_within_s


def test_should_wait_quietly_when_restart_confirmed():
    st = WatchState()
    check(obs(0), st, LABEL, T)
    run_until(st, 15, 45, term=live_term(fg="zsh"))
    assert session_started(st) is True and st.pending_back is None
    assert session_started(st) is False


def test_should_give_up_after_three_restarts_in_30_minutes():
    st = WatchState()
    check(obs(0), st, LABEL, T)
    actions = []
    now = 15
    for _ in range(4):
        out = run_until(st, now, now + 60, term=live_term(fg="zsh"))
        actions += [a for _, a, _ in out if a != "not_back"]
        session_started(st) if actions and actions[-1] == "restart" else None
        now += 75
    assert actions == ["restart", "restart", "restart", "give_up"]
    assert run_until(st, now, now + 300, term=live_term(fg="zsh")) == []  # stays quiet


def test_manual_restart_should_clear_give_up():
    st = WatchState(managed=True, gave_up=True)
    manual_restart(st, 100)
    assert st.gave_up is False and st.pending_back == 100


def test_should_not_act_when_plugin_check_cant_tell():
    # 2026-12-02: systemd's PrivateTmp hid /proc/<pid>/cwd, and "can't tell" counted as "no plugin"
    st = WatchState()
    assert run_until(st, 0, 600, plugin=None) == []
    assert st.plugin_seen == "unknown" and st.plugin_seen_at == 600


def test_should_rearm_after_give_up_when_plugin_check_passes_again():
    st = WatchState(managed=True, gave_up=True, restarts=[0.0, 75.0, 150.0])
    check(obs(200, plugin=None), st, LABEL, T)
    assert st.gave_up is True  # "can't tell" isn't a pass
    check(obs(215), st, LABEL, T)
    assert st.gave_up is False and st.plugin_seen == "running"
    # Within the 30 minutes the backoff still holds: the next failure gives up again, once
    out = run_until(st, 230, 400, plugin=False)
    assert [a for _, a, _ in out] == ["give_up"]


def test_should_record_what_it_saw_for_doctor():
    st = WatchState()
    check(obs(10, plugin=False), st, LABEL, T)
    assert (st.plugin_seen, st.plugin_seen_at) == ("missing", 10)
    check(obs(25, term=live_term(fg="zsh")), st, LABEL, T)  # no live claude: the last verdict stays
    assert (st.plugin_seen, st.plugin_seen_at) == ("missing", 10)


def test_state_should_round_trip():
    st = WatchState(managed=True, restarts=[1.0])
    assert WatchState.from_json(st.to_json()) == st
