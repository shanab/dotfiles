"""Config, the real Herdr wrapper against a fake hc, the plugin process check, the Discord sender,
the slash command callbacks, doctor and main."""
import asyncio
import json
import os
import shutil
import subprocess
import sys
import types

import discord
import pytest
from discord import app_commands
from discord_support import FakeHerdr, FakeRunner, FakeSender, run

from boxdesk_discord import commands, config, doctor, main
from boxdesk_discord.core import Companion
from boxdesk_discord.discord_io import DiscordSender, make_view
from boxdesk_discord.herdr import Herdr, HerdrError, plugin_running, screen_tail

BASH = shutil.which("bash")


def fake_bin(tmp_path, name, body):
    d = tmp_path / "bin"
    d.mkdir(exist_ok=True)
    p = d / name
    p.write_text(f"#!{BASH}\n{body}\n")
    p.chmod(0o755)
    return str(p)


# -- config


def test_config_should_apply_overrides_and_ignore_other_tables(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('terminal = "discord-t"\nwatchdog = false\n[timing]\nrestart_after_s = 5\n'
                 '[screen]\nmax_lines = "40"\n[voice]\nthreads = 4\n')
    c = config.load(str(p))
    assert (c.terminal, c.watchdog, c.timing.restart_after_s, c.screen.max_lines) == ("discord-t", False, 5.0, 40)


def test_config_should_use_defaults_when_file_missing(tmp_path):
    c = config.load(str(tmp_path / "none.toml"))
    assert c.terminal == "discord" and c.timing.max_restarts == 3


def test_shipped_config_should_load_with_the_defaults():
    here = os.path.join(os.path.dirname(__file__), "..", "config.toml")
    assert config.load(here) == config.Config()


def test_read_token_should_find_key_and_fail_without(tmp_path):
    p = tmp_path / ".env"
    p.write_text('OTHER=1\nDISCORD_BOT_TOKEN="abc.def"\n')
    assert config.read_token(str(p)) == "abc.def"
    p.write_text("OTHER=1\n")
    with pytest.raises(RuntimeError):
        config.read_token(str(p))


def test_read_owners_should_return_ids_or_nothing(tmp_path):
    p = tmp_path / "a.json"
    p.write_text('{"allowFrom": ["42", "x", 7]}')
    assert config.read_owners(str(p)) == ["42", "7"]
    p.write_text("not json")
    assert config.read_owners(str(p)) == []
    assert config.read_owners(str(tmp_path / "none")) == []


# -- herdr


@pytest.fixture
def hc(tmp_path):
    return fake_bin(tmp_path, "hc", r'''
case "$1 $2" in
  "get discord") echo '{"state":"live","foreground":{"name":"claude"},"labels":{}}' ;;
  "get gone") echo '{"error":{"kind":"not_found","message":"no terminal"}}' >&2; exit 3 ;;
  "get broken") echo '{"error":{"kind":"io","message":"server down"}}' >&2; exit 1 ;;
  "get garbage") echo 'garbage' ;;
  "get slow") sleep 5 ;;
  "read discord") echo '{"complete":true,"how":"screen","text":"a\nb\n"}' ;;
  "interrupt discord") echo '{"key":"esc","outcome":"stopped"}' ;;
esac''')


def test_herdr_should_parse_answers_and_errors(hc):
    h = Herdr(hc, timeout=1)
    assert run(h.get("discord"))["foreground"]["name"] == "claude"
    assert run(h.get("gone")) == {}
    assert run(h.read("discord")) == "a\nb\n"
    assert run(h.interrupt("discord"))["outcome"] == "stopped"
    for t in ("broken", "garbage", "slow"):
        with pytest.raises(HerdrError):
            run(h.get(t))
    with pytest.raises(HerdrError):
        run(Herdr("/nonexistent/hc").get("discord"))


def test_screen_tail_should_drop_trailing_blank_lines():
    assert screen_tail("a\nb\nc  \n\n\n", 2) == "b\nc"
    assert screen_tail("a", 0) == ""


def test_plugin_running_should_find_server_ts_under_the_process(tmp_path):
    d = tmp_path / "plugins" / "discord" / "0.0.6"
    d.mkdir(parents=True)
    p = subprocess.Popen(["sh", "-c", "sleep 30", "server.ts"], cwd=d)
    try:
        for _ in range(50):
            if plugin_running(os.getpid()):
                break
            asyncio.run(asyncio.sleep(0.02))
        assert plugin_running(os.getpid()) is True
    finally:
        p.kill()
        p.wait()
    assert plugin_running(os.getpid()) is False
    assert plugin_running(None) is False


def test_plugin_running_should_say_cant_tell_when_cwd_unreadable(tmp_path, monkeypatch):
    # What a sandbox does to /proc/<pid>/cwd (systemd's PrivateTmp, 2026-12-02)
    from boxdesk_discord import herdr

    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "server.ts"], cwd=tmp_path)
    try:
        for _ in range(100):
            if p.pid in herdr._children().get(os.getpid(), []):
                break
            asyncio.run(asyncio.sleep(0.02))

        def denied(path):
            raise PermissionError(13, "Permission denied", path)

        monkeypatch.setattr(herdr.os, "readlink", denied)
        assert plugin_running(os.getpid()) is None
    finally:
        p.kill()
        p.wait()


# -- Discord sender


class FakeMsg:
    def __init__(self, i):
        self.id = i
        self.edits = []

    async def edit(self, **kw):
        self.edits.append(kw)


class FakeChannel:
    def __init__(self):
        self.id = 99
        self.sent = []
        self.msgs = {}

    async def send(self, text, **kw):
        m = FakeMsg(len(self.sent) + 1)
        self.sent.append((text, kw))
        self.msgs[m.id] = m
        return m

    def get_partial_message(self, i):
        return self.msgs.setdefault(i, FakeMsg(i))


class FakeClient:
    def __init__(self, ready=True):
        self.ready = ready
        self.ch = FakeChannel()

    def is_ready(self):
        return self.ready

    def owners(self):
        return ["42"]

    async def dm(self, uid):
        return self.ch

    def get_partial_messageable(self, i):
        return self.ch


def test_sender_should_dm_owners_without_mentions_and_edit_by_id():
    c = FakeClient()

    async def go():
        s = DiscordSender(c)
        refs = await s.post("hi", [("bw:screen", "Show screen"), ("bw:stop", "Stop turn")])
        await s.edit(refs, "done")
        return refs

    refs = run(go())
    text, kw = c.ch.sent[0]
    assert refs == [["99", "1"]] and text == "hi"
    assert kw["allowed_mentions"].to_dict()["parse"] == []
    assert [b.custom_id for b in kw["view"].children] == ["bw:screen", "bw:stop"]
    assert c.ch.msgs[1].edits[0]["content"] == "done" and kw["view"].children[1].style == discord.ButtonStyle.danger


def test_sender_should_raise_when_not_connected():
    with pytest.raises(ConnectionError):
        run(DiscordSender(FakeClient(ready=False)).post("hi"))
    assert run(asyncio.sleep(0, make_view(None))) is None


# -- slash commands


class Resp:
    def __init__(self):
        self.calls = []

    async def defer(self, **kw):
        self.calls.append(("defer", kw))

    async def send_message(self, text, **kw):
        self.calls.append(("send", text, kw))


class Follow:
    def __init__(self):
        self.sent = []

    async def send(self, text, **kw):
        self.sent.append(text)


def inter(user=42):
    return types.SimpleNamespace(user=types.SimpleNamespace(id=user), response=Resp(), followup=Follow())


@pytest.fixture
def tree_core(cfg):
    async def make():
        client = discord.Client(intents=discord.Intents.none())
        tree = app_commands.CommandTree(client)
        core = Companion(cfg, FakeHerdr(), FakeSender(), FakeRunner())
        commands.setup(tree, core)
        return tree, core

    return asyncio.run(make())


def test_commands_should_be_dm_only_guild_installed(tree_core):
    tree, _ = tree_core
    names = sorted(c.name for c in tree.get_commands())
    assert names == sorted(commands.COMMANDS)
    for c in tree.get_commands():
        d = c.to_dict(tree)
        assert d["contexts"] == [1] and d["integration_types"] == [0]


@pytest.mark.parametrize("name,args,want", [
    ("status", {}, "**boxdesk Discord session**"), ("stop", {}, "Pressed esc"), ("screen", {"lines": 5}, "```"),
])
def test_command_should_answer_owner_ephemerally(tree_core, name, args, want, monkeypatch):
    tree, core = tree_core

    async def version():
        return "2.1.331"

    monkeypatch.setattr(commands, "claude_version", version)
    i = inter()
    run(tree.get_command(name).callback(i, **args))
    assert i.response.calls[0] == ("defer", {"ephemeral": True, "thinking": True}) and want in i.followup.sent[0]


@pytest.mark.parametrize("name", commands.COMMANDS)
def test_command_should_refuse_non_owner(tree_core, name):
    tree, core = tree_core
    i = inter(user=7)
    run(tree.get_command(name).callback(i))
    assert i.response.calls == [("send", "Not authorized.", {"ephemeral": True})]
    assert core.herdr.calls == [] and core.runner.calls == []


def test_restart_should_only_ask_first(tree_core):
    tree, core = tree_core
    i = inter()
    run(tree.get_command("restart").callback(i, fresh=True))
    kind, text, kw = i.response.calls[0]
    assert "fresh session" in text and kw["view"].children[0].custom_id == "bw:restart:fresh"
    assert core.runner.calls == []


def test_claude_version_should_handle_missing_binary(monkeypatch):
    commands._version_cache.clear()
    monkeypatch.setenv("PATH", "/nonexistent")
    assert run(commands.claude_version()) is None


# -- doctor and main


def test_doctor_should_report_each_part_without_secrets(cfg, tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    (home / ".local/share/boxdesk-discord").mkdir(parents=True)
    (home / ".local/share/boxdesk-discord/claude-settings.json").write_text("{}")
    (home / ".claude").mkdir()
    (home / ".claude/settings.json").write_text('{"enabledPlugins": {"discord@claude-plugins-official": true}}')
    srv = home / ".claude/plugins/cache/claude-plugins-official/discord/0.0.6"
    srv.mkdir(parents=True)
    (srv / "server.ts").write_text("name: 'reply'\nname: 'edit_message'\n")
    tok = tmp_path / ".env"
    tok.write_text("DISCORD_BOT_TOKEN=sekrit-v\n")  # short: the public repo's pre-push check flags long ones
    tok.chmod(0o600)
    cfg.token_file = str(tok)
    fake_bin(tmp_path, "hc", """echo '{"state":"live","pid":1,"foreground":{"name":"claude"},"labels":{},"status":{"state":"idle"}}'""")
    fake_bin(tmp_path, "systemctl", "echo active")
    fake_bin(tmp_path, "boxdesk-discord-hook", "exit 0")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    monkeypatch.setattr(doctor, "_api", lambda token, path: {"id": "1"} if path.endswith("@me")
                        else [{"name": n} for n in ("status", "stop", "screen")])
    monkeypatch.setattr(doctor, "plugin_running", lambda pid: True)
    code = doctor.main(cfg)
    out = capsys.readouterr().out
    assert code == 0 and "sekrit" not in out
    for frag in ("ok    token file", "ok    owners: 1", "ok    terminal: discord: live", "warn  launcher",
                 "ok    plugin process", "ok    plugin tools", "warn  plugin elsewhere", "warn  commands: missing restart",
                 "ok    service: active", "warn  last hook event: none"):
        assert frag in out, frag
    assert doctor.main(cfg, as_json=True) == 0
    assert any(r["check"] == "service" for r in json.loads(capsys.readouterr().out))


def test_doctor_should_fail_when_token_and_terminal_missing(cfg, tmp_path, monkeypatch, capsys):
    cfg.token_file = str(tmp_path / "missing.env")
    fake_bin(tmp_path, "hc", """echo '{"error":{"kind":"not_found","message":"no terminal"}}' >&2; exit 3""")
    fake_bin(tmp_path, "systemctl", "echo inactive")
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert doctor.main(cfg) == 1
    out = capsys.readouterr().out
    assert "FAIL  token file" in out and "FAIL  terminal" in out and "FAIL  service: inactive" in out


def test_main_should_run_doctor_and_reject_unknown(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(doctor, "main", lambda cfg, as_json=False: seen.setdefault("json", as_json) and 0 or 0)
    assert main.main(["--config", str(tmp_path / "none.toml"), "doctor", "--json"]) == 0 and seen["json"] is True
    with pytest.raises(SystemExit):
        main.main(["nope"])


def test_loop_should_survive_errors():
    calls = []

    async def boom():
        calls.append(1)
        if len(calls) == 1:
            raise ValueError("x")
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(main._loop(0, boom, "test"))
    assert len(calls) == 2


def test_module_should_be_runnable():
    r = subprocess.run([sys.executable, "-m", "boxdesk_discord.main", "--help"], capture_output=True, text=True,
                       env=dict(os.environ, PYTHONPATH=os.path.join(os.path.dirname(__file__), "..", "src")))
    assert r.returncode == 0 and "doctor" in r.stdout


def write_watch(cfg, **watch):
    os.makedirs(cfg.state, exist_ok=True)
    with open(os.path.join(cfg.state, "state.json"), "w") as f:
        json.dump({"watch": watch}, f)


@pytest.mark.parametrize("watch, level, words", [
    ({"plugin_seen": "running", "plugin_seen_at": 1000}, "ok", "sees the plugin"),
    ({"plugin_seen": "unknown", "plugin_seen_at": 1000}, "FAIL", "can't check"),
    ({"plugin_seen": "missing", "plugin_seen_at": 1000}, "FAIL", "will restart"),
    ({"plugin_seen": "running", "plugin_seen_at": 100}, "warn", "910s ago"),
    ({"plugin_seen": "running", "plugin_seen_at": 1000, "gave_up": True}, "FAIL", "gave up"),
])
def test_doctor_should_report_what_the_service_saw(cfg, watch, level, words):
    write_watch(cfg, **watch)
    lv, name, detail = doctor.service_view(cfg, live=True, now=1010)
    assert (lv, name) == (level, "service's view") and words in detail


def test_doctor_service_view_should_warn_without_state(cfg):
    assert doctor.service_view(cfg, live=True, now=0)[0] == "warn"
