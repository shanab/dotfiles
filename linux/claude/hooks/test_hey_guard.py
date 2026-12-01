"""Tests for hey-guard.py: run with `python3 linux/claude/hooks/test_hey_guard.py`."""
import importlib.util
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).parent
spec = importlib.util.spec_from_file_location("hey_guard", HERE / "hey-guard.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

ALLOW = [
    "hey box view imbox",
    "hey box list --json",
    "hey thread read 12345",
    "hey search 'quarterly planning' --jq '.data[].topic_id'",
    "hey box view imbox --json --all --jq '{notice, next: .data.next_page} | .notice'",
    "hey --account all box view imbox",
    "hey -P work search invoice",
    "HEY_NONINTERACTIVE=1 hey auth status --json",
    "/home/shanab/.local/share/mise/shims/hey draft list",
    "hey compose --to a@b.c --subject Hi -m 'Hello' --draft",
    "hey compose --draft=true --to a@b.c -m x",
    "hey reply 123 -m 'Thanks' --draft",
    "hey reply 123 -m 'Thanks' --dry-run",
    "hey draft edit 55 --to a@b.c",
    "hey draft show 55 --json",
    "hey box view imbox --json | head -20",
    "hey thread read 1 && hey thread read 2",
    "hey compose --help",
    "hey --version",
    "timeout 30 hey box list",
    "hey event week",
    "hey contact note show 9",
]
ASK = [
    "hey compose --to a@b.c --subject Hi -m 'Hello'",
    "hey compose --to a@b.c -m 'remember to use --draft next time'",
    "hey compose --draft=false --to a@b.c -m x",
    "hey reply 123 -m 'Sure'",
    "hey forward 123 --to a@b.c",
    "hey draft send 55",
    "hey bulk-reply send 1 2 3 -m hi",
    "hey share 123",
    "hey mcp",
    "hey auth login",
    "hey",
    "hey compose --draft --to a@b.c -m x && hey draft send 7",
    "hey thread read 1; hey draft send 7",
    "echo $(hey draft send 7)",
    "echo `hey draft send 7`",
    "bash -c 'hey reply 1 -m yes'",
    "eval hey forward 1 --to x@y.z",
    "xargs -n1 hey draft send < ids.txt",
    "mise exec -- hey compose --to a@b.c -m hi",
    "ssh boxdesk hey compose --to a@b.c -m hi",
    "ssh boxdesk 'hey draft send 3'",
    "printf 'hi' | hey compose --to a@b.c --subject x",
    "hey compose --to a@b.c -m 'two\nlines'",
]
NONE = [
    "ls -la",
    "git status",
    "grep -r hey docs/",
    "echo hey there",
    "hey trash 123",
    "hey seen 1 2 3",
    "hey label add 5 --label work",
    "hey box view imbox > /tmp/imbox.json",
    "hey box view imbox | python3 -c 'import sys; print(1)'",
    "ssh boxdesk hey box list",
    "ssh boxdesk 'hey box list'",
    "hey event add 'Dentist' --starts-on 2026-12-03",
    "hey unknowncommand",
]


def run(cases, expected):
    bad = []
    for c in cases:
        d, _ = guard.decide(c)
        if d != expected:
            bad.append((c, d))
    return bad


def test_allow():
    assert run(ALLOW, "allow") == []


def test_ask():
    assert run(ASK, "ask") == []


def test_none():
    assert run(NONE, None) == []


def test_hook_protocol():
    """The script reads the hook event on stdin and prints Claude Code's PreToolUse answer."""
    def call(command):
        event = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "t",
                 "tool_input": {"command": command}}
        p = subprocess.run([sys.executable, str(HERE / "hey-guard.py")], input=json.dumps(event),
                           capture_output=True, text=True, env={"HOME": "/tmp/hey-guard-test"})
        assert p.returncode == 0
        return json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else None
    assert call("hey draft send 1")["permissionDecision"] == "ask"
    assert call("hey box list")["permissionDecision"] == "allow"
    assert call("git status") is None
    p = subprocess.run([sys.executable, str(HERE / "hey-guard.py")], input="not json", capture_output=True, text=True)
    assert p.returncode == 0 and p.stdout == ""


if __name__ == "__main__":
    failures = {"allow": run(ALLOW, "allow"), "ask": run(ASK, "ask"), "none": run(NONE, None)}
    for k, v in failures.items():
        for c, d in v:
            print(f"FAIL expected {k}: {c!r} -> {d}")
    test_hook_protocol()
    total = len(ALLOW) + len(ASK) + len(NONE)
    print("failures:", sum(len(v) for v in failures.values()), "of", total)
