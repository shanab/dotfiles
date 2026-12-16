"""boxdesk-discord doctor: checks the setup end to end. Prints no secrets; exit 1 when a check fails."""
import glob
import json
import os
import shutil
import stat
import subprocess
import time
import urllib.request

from .config import Config, read_owners, read_token
from .herdr import has_label, is_live_claude, plugin_running
from .hookrec import read_tail

OURS = {"status", "stop", "screen", "restart"}
PLUGIN_GLOB = "~/.claude/plugins/cache/claude-plugins-official/discord/*/server.ts"


def _api(token: str, path: str):
    req = urllib.request.Request("https://discord.com/api/v10" + path, headers={
        "Authorization": "Bot " + token, "User-Agent": "DiscordBot (boxdesk-discord, 1)"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def service_view(cfg: Config, live: bool, now: float | None = None) -> tuple[str, str, str]:
    """What the running service last saw of the plugin, and whether its watchdog gave up. The service runs in
    systemd's sandbox, so its view can differ from this shell's (2026-12-02: PrivateTmp hid /proc/<pid>/cwd, and
    the watchdog restarted a healthy session three times)."""
    now = time.time() if now is None else now
    try:
        with open(os.path.join(cfg.state, "state.json")) as f:
            watch = json.load(f).get("watch") or {}
    except (OSError, ValueError, AttributeError):
        return "warn", "service's view", f"no state in {cfg.state} yet"
    seen, at = watch.get("plugin_seen") or "", watch.get("plugin_seen_at")
    fresh = at is not None and now - at <= 3 * cfg.timing.watchdog_every_s + 15
    if watch.get("gave_up"):
        return "FAIL", "service's view", "the watchdog gave up restarting; /restart (or discord-session restart)"
    if not live or not seen:
        return "ok" if not live else "warn", "service's view", "no live session checked yet"
    if not fresh:
        return "warn", "service's view", f"last check {int(now - at)}s ago: is the service running and active?"
    if seen == "running":
        return "ok", "service's view", "the service sees the plugin"
    if seen == "missing":
        return "FAIL", "service's view", "the service sees no plugin: it will restart the session"
    return "FAIL", "service's view", "the service can't check the plugin: /proc is hidden in its sandbox"


def checks(cfg: Config) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []

    def add(level, name, detail=""):
        out.append((level, name, detail))

    # token and access
    tf = cfg.path("token_file")
    token = None
    try:
        mode = stat.S_IMODE(os.stat(tf).st_mode)
        token = read_token(tf)
        add("ok" if mode == 0o600 else "warn", "token file", f"{tf}, mode {oct(mode)}")
    except (OSError, RuntimeError) as e:
        add("FAIL", "token file", f"{tf}: {type(e).__name__}")
    owners = read_owners(cfg.access_file)
    add("ok" if owners else "FAIL", "owners", f"{len(owners)} in allowFrom of {cfg.access_file}")

    # herdr-core, the terminal and the plugin
    term = {}
    try:
        r = subprocess.run(["hc", "get", cfg.terminal, "--json"], capture_output=True, text=True, timeout=10)
        term = json.loads(r.stdout.strip() or r.stderr.strip() or "{}")
        if "error" in term:
            add("FAIL", "terminal", f"{cfg.terminal}: {term['error'].get('message')}")
            term = {}
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        add("FAIL", "hc", type(e).__name__)
    if term:
        live = is_live_claude(term)
        add("ok" if live else "FAIL", "terminal", f"{cfg.terminal}: {term.get('state')}, "
            f"{(term.get('foreground') or {}).get('name')}, agent {(term.get('status') or {}).get('state')}")
        add("ok" if has_label(term, cfg.launcher_label) else "warn", "launcher",
            "started by discord-session" if has_label(term, cfg.launcher_label)
            else "not started by discord-session: no hooks, and the watchdog leaves it alone")
        if live:
            seen = plugin_running(term.get("pid"))
            add({True: "ok", False: "FAIL"}.get(seen, "warn"), "plugin process",
                {True: "bun server.ts under claude", False: "no bun server.ts under claude"}.get(
                    seen, "can't tell: /proc doesn't show the processes' working directories here"))
        add(*service_view(cfg, live))

    # hooks
    settings = os.path.expanduser("~/.local/share/boxdesk-discord/claude-settings.json")
    add("ok" if os.path.exists(settings) else "FAIL", "session settings", settings)
    hook = shutil.which("boxdesk-discord-hook")
    add("ok" if hook else "FAIL", "hook", hook or "boxdesk-discord-hook not on PATH")
    spool = os.path.join(cfg.state, "spool.jsonl")
    recs = read_tail(spool, 64 * 1024)
    if recs:
        age = time.time() - recs[-1].get("ts", 0) / 1000
        busy = (term.get("status") or {}).get("state") in ("working", "blocked")
        add("warn" if busy and age > 300 else "ok", "last hook event",
            f"{recs[-1].get('ev')} {int(age)}s ago" + (" while the agent works" if busy and age > 300 else ""))
    else:
        add("warn", "last hook event", f"none in {spool}")

    # the plugin: tool names the hook relies on, and no slash commands of its own
    srcs = sorted(glob.glob(os.path.expanduser(PLUGIN_GLOB)))
    if srcs:
        text = open(srcs[-1]).read()
        names_ok = "name: 'reply'" in text and "name: 'edit_message'" in text
        add("ok" if names_ok else "warn", "plugin tools", f"{srcs[-1].split('/')[-2]}: reply and edit_message"
            + ("" if names_ok else " not found; the reply guarantee may miss replies"))
        cmds = "applicationCommands" in text or "application.commands" in text or "bw:" in text
        add("warn" if cmds else "ok", "plugin commands", "the plugin registers slash commands or uses bw: ids"
            if cmds else "none registered by the plugin")
    else:
        add("warn", "plugin", "server.ts not found")
    try:
        user = json.load(open(os.path.expanduser("~/.claude/settings.json")))
        on = (user.get("enabledPlugins") or {}).get("discord@claude-plugins-official")
        add("warn" if on else "ok", "plugin elsewhere", "on in the user settings: every Claude session starts a bot "
            "connection" if on else "off in the user settings, on only in the Discord session")
    except (OSError, ValueError):
        add("warn", "plugin elsewhere", "~/.claude/settings.json unreadable")

    # Discord: commands registered for the app
    if token:
        try:
            app = _api(token, "/applications/@me")
            names = {c["name"] for c in _api(token, f"/applications/{app['id']}/commands")}
            missing = OURS - names
            add("warn" if missing else "ok", "commands", "registered" if not missing
                else f"missing {', '.join(sorted(missing))} (registered: {', '.join(sorted(names)) or 'none'})")
        except Exception as e:
            add("warn", "commands", f"couldn't ask Discord: {type(e).__name__}")

    # the service
    try:
        r = subprocess.run(["systemctl", "--user", "is-active", "boxdesk-discord"], capture_output=True, text=True,
                           timeout=10)
        add("ok" if r.stdout.strip() == "active" else "FAIL", "service", r.stdout.strip() or "unknown")
    except (OSError, subprocess.TimeoutExpired):
        add("warn", "service", "systemctl not available")
    return out


def main(cfg: Config, as_json: bool = False) -> int:
    res = checks(cfg)
    if as_json:
        print(json.dumps([{"level": lv, "check": n, "detail": d} for lv, n, d in res], indent=1))
    else:
        for lv, n, d in res:
            print(f"{lv:<4}  {n}: {d}")
    return 1 if any(lv == "FAIL" for lv, _, _ in res) else 0
