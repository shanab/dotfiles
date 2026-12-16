"""Configuration: ~/.config/boxdesk-discord/config.toml (no secrets), every key optional."""
import json
import os
import re
import tomllib
from dataclasses import dataclass, field, fields

DEFAULT_PATH = "~/.config/boxdesk-discord/config.toml"


@dataclass
class Timing:
    spool_poll_s: float = 0.5
    herdr_poll_s: float = 5.0
    watchdog_every_s: float = 15.0
    progress_after_s: float = 45.0
    progress_edit_every_s: float = 10.0
    blocked_notice_after_s: float = 20.0
    approval_relay_check_s: float = 30.0
    restart_after_s: float = 30.0
    plugin_missing_after_s: float = 60.0
    back_within_s: float = 90.0
    max_restarts: int = 3
    restart_window_min: float = 30.0


@dataclass
class Screen:
    notice_lines: int = 15
    default_lines: int = 25
    max_lines: int = 60


@dataclass
class Config:
    terminal: str = "discord"
    access_file: str = "~/.claude/channels/discord/access.json"
    token_file: str = "~/.claude/channels/discord/.env"
    state_dir: str = "~/.local/state/boxdesk-discord"
    session_cmd: str = "discord-session"
    # The watchdog only restarts a terminal that discord-session started (it carries this label),
    # so the companion never restarts a session it didn't launch.
    launcher_label: str = "boxdesk.launcher=discord-session"
    watchdog: bool = True
    timing: Timing = field(default_factory=Timing)
    screen: Screen = field(default_factory=Screen)

    def path(self, name: str) -> str:
        return os.path.expanduser(getattr(self, name))

    @property
    def state(self) -> str:
        return os.path.expanduser(os.environ.get("BOXDESK_DISCORD_STATE") or self.state_dir)


def _apply(obj, data: dict):
    known = {f.name: f for f in fields(obj)}
    for k, v in data.items():
        if k not in known:
            continue  # unknown keys (other tables, e.g. [voice]) are someone else's
        cur = getattr(obj, k)
        if isinstance(cur, (Timing, Screen)) and isinstance(v, dict):
            _apply(cur, v)
        elif isinstance(cur, bool):
            setattr(obj, k, bool(v))
        elif isinstance(cur, (int, float)) and not isinstance(cur, bool):
            setattr(obj, k, type(cur)(v))
        else:
            setattr(obj, k, str(v))


def load(path: str | None = None) -> Config:
    cfg = Config()
    p = os.path.expanduser(path or os.environ.get("BOXDESK_DISCORD_CONFIG") or DEFAULT_PATH)
    if os.path.exists(p):
        with open(p, "rb") as f:
            _apply(cfg, tomllib.load(f))
    return cfg


def read_token(path: str) -> str:
    """The bot token from the plugin's .env. Never log or print it."""
    with open(os.path.expanduser(path)) as f:
        for line in f:
            m = re.match(r"^DISCORD_BOT_TOKEN=(.*)$", line.strip())
            if m:
                return m.group(1).strip().strip('"').strip("'")
    raise RuntimeError("DISCORD_BOT_TOKEN not found in the token file")


def read_owners(path: str) -> list[str]:
    """Who may use the companion and gets its DMs: the plugin's top-level allowFrom, re-read on each use."""
    try:
        with open(os.path.expanduser(path)) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    return [str(x) for x in data.get("allowFrom") or [] if str(x).isdigit()]
