"""hosts/boxdesk/bin/boxdesk-agents-start against fakes: the boot sequence where herdr-core restores terminals
that report "starting" and then settle as shells (2026-12-02). Runs from the repo; skipped in the Nix
build, whose source is only hosts/boxdesk/discord/."""
import os
import shutil
import subprocess

import pytest
from discord_support import ROOT

SCRIPT = os.path.normpath(os.path.join(ROOT, "..", "bin", "boxdesk-agents-start"))
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(not (os.path.exists(SCRIPT) and BASH and shutil.which("jq")),
                                reason="needs the repo's hosts/boxdesk/bin, bash and jq")


@pytest.fixture
def env(tmp_path):
    home = tmp_path / "home"
    bin_ = home / ".local" / "bin"  # the script puts ~/.local/bin first on PATH
    bin_.mkdir(parents=True)
    log = tmp_path / "calls.log"

    def fake(name, body):
        (bin_ / name).write_text(f"#!{BASH}\n{body}\n")
        (bin_ / name).chmod(0o755)

    # hc get <name>: "<dir>/<name>.starting" holds how many answers still report no program,
    # then "<dir>/<name>.json" is the terminal (missing file: no terminal).
    fake("hc", f'''echo "hc $*" >> {log}
d={tmp_path}/terms
case "$1" in
  get)
    n=$(cat "$d/$2.starting" 2>/dev/null || echo 0)
    if (( n > 0 )); then echo $((n - 1)) > "$d/$2.starting"; echo '{{"state":"live","foreground":null}}'; exit 0; fi
    [[ -s "$d/$2.json" ]] && cat "$d/$2.json" || {{ echo '{{"error":{{"kind":"not_found"}}}}' >&2; exit 3; }} ;;
esac
exit 0''')
    fake("curl", "exit 0")
    fake("discord-session", f'echo "discord-session $*" >> {log}')
    (tmp_path / "terms").mkdir()
    e = {"HOME": str(home), "PATH": os.environ["PATH"]}
    return e, tmp_path, log


def restored(tmp, name, fg, starting):
    (tmp / "terms" / f"{name}.json").write_text(f'{{"state":"live","foreground":{{"name":"{fg}"}}}}')
    (tmp / "terms" / f"{name}.starting").write_text(str(starting))


def agents_start(e):
    return subprocess.run([BASH, SCRIPT], env=e, capture_output=True, text=True, timeout=60)


def calls(log):
    return log.read_text().splitlines() if log.exists() else []


def test_should_replace_rc_when_restored_terminal_settles_as_a_shell(env):
    e, tmp, log = env
    restored(tmp, "rc", "zsh", 3)
    r = agents_start(e)
    assert r.returncode == 0, r.stderr
    assert "rc: started" in r.stdout
    runs = [c for c in calls(log) if c.startswith("hc run")]
    assert len(runs) == 1 and "--name rc" in runs[0] and "claude remote-control" in runs[0]
    assert calls(log).index("hc server start") < calls(log).index(runs[0])
    assert "discord-session start" in calls(log)


def test_should_leave_rc_when_restored_terminal_settles_as_claude(env):
    e, tmp, log = env
    restored(tmp, "rc", "claude", 3)
    r = agents_start(e)
    assert "rc: already running (claude)" in r.stdout
    assert not [c for c in calls(log) if c.startswith("hc run")]


def test_should_start_rc_when_missing(env):
    e, tmp, log = env
    r = agents_start(e)
    assert "rc: started" in r.stdout


def test_should_count_starting_as_running_after_the_wait(env):
    e, tmp, log = env
    restored(tmp, "rc", "zsh", 999)
    r = agents_start(dict(e, STARTING_WAIT_S="1"))
    assert "rc: already running (starting)" in r.stdout
    assert not [c for c in calls(log) if c.startswith("hc run")]
