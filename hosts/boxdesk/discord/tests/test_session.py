"""discord-session against a fake hc that records its arguments."""
import json
import os
import shutil
import subprocess

import pytest
from discord_support import ROOT, SID

SCRIPT = os.path.join(ROOT, "session", "discord-session")
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(not (BASH and shutil.which("jq")), reason="needs bash and jq")


@pytest.fixture
def env(tmp_path):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    log = tmp_path / "hc.log"
    # The fake hc: `get` answers from $FAKE_TERM (a file with the terminal's JSON, or missing);
    # `kill` turns it finished; every call is logged one per line, arguments NUL-separated.
    (bin_ / "hc").write_text(f"""#!{BASH}
printf '%s\\0' "$@" >> {log}; echo >> {log}
case "$1" in
  get)
    # "$FAKE_TERM.starting" holds how many more answers report no foreground program yet
    n=$(cat "$FAKE_TERM.starting" 2>/dev/null || echo 0)
    if (( n > 0 )); then echo $((n - 1)) > "$FAKE_TERM.starting"; echo '{{"state":"live","foreground":null}}'; exit 0; fi
    [[ -s "$FAKE_TERM" ]] && cat "$FAKE_TERM" || {{ echo '{{"error":{{"kind":"not_found"}}}}' >&2; exit 3; }} ;;
  kill) [[ -s "$FAKE_TERM" ]] && echo '{{"state":"finished"}}' > "$FAKE_TERM" ;;
  rm) : > "$FAKE_TERM" ;;
esac
exit 0
""")
    (bin_ / "hc").chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    # The fake hc first; coreutils and jq from wherever they are (the Nix build has no /usr/bin)
    e = {"PATH": f"{bin_}:{os.environ['PATH']}", "HOME": str(home),
         "FAKE_TERM": str(tmp_path / "term.json"), "BOXDESK_DISCORD_STATE": str(tmp_path / "state")}
    return e, tmp_path


def term(tmp, fg):
    (tmp / "term.json").write_text(json.dumps({"state": "live", "foreground": {"name": fg}}))


def session(e, *args):
    return subprocess.run([BASH, SCRIPT, *args], env=e, capture_output=True, text=True, timeout=30)


def calls(tmp):
    log = tmp / "hc.log"
    if not log.exists():
        return []
    return [line.strip("\0").split("\0") for line in log.read_text().splitlines() if line]


def runs(tmp):
    return [c for c in calls(tmp) if c[0] == "run"]


def test_start_should_launch_with_label_keep_and_flags_when_missing(env):
    e, tmp = env
    r = session(e, "start")
    assert r.returncode == 0, r.stderr
    [c] = runs(tmp)
    assert c[:9] == ["run", "--bg", "--keep", "--no-parent", "--name", "discord", "--cwd", e["HOME"] + "/src",
                     "--label"] and c[9] == "boxdesk.launcher=discord-session"
    claude = c[c.index("claude"):]
    assert claude[:3] == ["claude", "--name", "discord"]
    assert ["--channels", "plugin:discord@claude-plugins-official"] == claude[3:5]
    assert "--resume" not in claude and claude[-4:] == ["--disallowedTools", "AskUserQuestion", "EnterPlanMode",
                                                        "ExitPlanMode"]
    assert f"BOXDESK_DISCORD_STATE={tmp}/state" in c


def test_start_should_do_nothing_when_claude_runs(env):
    e, tmp = env
    term(tmp, "claude")
    r = session(e, "start")
    assert r.returncode == 0 and "already running (claude)" in r.stdout and runs(tmp) == []


def test_start_should_replace_kept_shell(env):
    e, tmp = env
    term(tmp, "zsh")
    assert session(e, "start").returncode == 0 and len(runs(tmp)) == 1


def transcript(e, sid=SID):
    d = os.path.join(e["HOME"], ".claude", "projects", "-home-shanab-src")
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, f"{sid}.jsonl"), "w").close()


def test_restart_should_resume_last_session_by_default(env):
    e, tmp = env
    term(tmp, "claude")
    (tmp / "state").mkdir()
    (tmp / "state" / "state.json").write_text(json.dumps({"tracker": {"session_id": SID}}))
    transcript(e)
    r = session(e, "restart")
    assert r.returncode == 0, r.stderr
    c = runs(tmp)[0]
    assert c[c.index("--resume") + 1] == SID
    assert [x[0] for x in calls(tmp)].index("kill") < [x[0] for x in calls(tmp)].index("run")


def test_restart_should_start_fresh_when_session_has_no_transcript(env):
    e, tmp = env
    term(tmp, "claude")
    (tmp / "state").mkdir()
    (tmp / "state" / "state.json").write_text(json.dumps({"tracker": {"session_id": SID}}))
    r = session(e, "restart")
    assert r.returncode == 0, r.stderr
    assert "--resume" not in runs(tmp)[0] and "no transcript yet; starting fresh" in r.stdout


def test_restart_fresh_should_not_resume(env):
    e, tmp = env
    (tmp / "state").mkdir()
    (tmp / "state" / "state.json").write_text(json.dumps({"tracker": {"session_id": SID}}))
    assert session(e, "restart", "--fresh").returncode == 0
    assert "--resume" not in runs(tmp)[0]


def test_stop_should_leave_marker_and_start_should_clear_it(env):
    e, tmp = env
    term(tmp, "claude")
    assert session(e, "stop").returncode == 0
    assert (tmp / "state" / "stopped").exists() and runs(tmp) == []
    assert session(e, "start").returncode == 0
    assert not (tmp / "state" / "stopped").exists()


def test_should_refuse_bad_session_id(env):
    e, tmp = env
    r = session(e, "restart", "--resume", "x; rm -rf /")
    assert r.returncode == 1 and "not a session id" in r.stderr and runs(tmp) == []


def test_should_pass_plugin_state_dir_when_set(env):
    e, tmp = env
    e = dict(e, DISCORD_STATE_DIR="/tmp/spike/channel", DISCORD_SESSION_TERMINAL="discord-t")
    assert session(e, "start").returncode == 0
    c = runs(tmp)[0]
    assert "DISCORD_STATE_DIR=/tmp/spike/channel" in c and c[c.index("--name") + 1] == "discord-t"


def test_should_print_usage_when_no_command(env):
    e, _ = env
    r = session(e)
    assert r.returncode == 2 and "discord-session start" in r.stdout


def restored(tmp, fg, starting):
    """A terminal herdr-core restored at boot: `starting` answers without a program, then `fg`."""
    term(tmp, fg)
    (tmp / "term.json.starting").write_text(str(starting))


def test_start_should_replace_restored_terminal_when_it_settles_as_a_shell(env):
    e, tmp = env
    restored(tmp, "zsh", 3)
    r = session(e, "start")
    assert r.returncode == 0 and r.stdout.strip() == "discord: started" and len(runs(tmp)) == 1


def test_start_should_leave_restored_terminal_when_it_settles_as_claude(env):
    e, tmp = env
    restored(tmp, "claude", 3)
    r = session(e, "start")
    assert "already running (claude)" in r.stdout and runs(tmp) == []


def test_start_should_count_starting_as_running_after_the_wait(env):
    e, tmp = env
    restored(tmp, "zsh", 999)
    r = session(dict(e, STARTING_WAIT_S="1"), "start")
    assert "already running (starting)" in r.stdout and runs(tmp) == []
