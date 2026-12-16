"""Helpers for the voice tests: the fake HOME, a fake Discord (API and CDN) on 127.0.0.1,
and prompts and messages shaped like the real ones (spikes S1, V3)."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
DISCORD_DIR = HERE.parent.parent  # hosts/boxdesk/discord
HOOK = DISCORD_DIR / "hook" / "boxdesk-discord-voice"
sys.path.insert(0, str(DISCORD_DIR / "voice"))

TOKEN = "fake-token"
OWNER = "111111111111111111"
STRANGER = "999999999999999999"
DM_CHAT = "222222222222222222"
GUILD_CHAT = "555555555555555555"
VOICE_ID = "333333333333333333"
CLIP_ID = "444444444444444444"
CLIP_PATH = f"/cdn/attachments/{DM_CHAT}/{CLIP_ID}/voice-message.ogg"
CLIP_BYTES = b"OggS fake opus clip"


def load_hook():
    loader = importlib.machinery.SourceFileLoader("boxdesk_discord_voice", str(HOOK))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Fakes:
    """The fake tools' state file, and the fake HOME."""

    def __init__(self, tmp: Path):
        self.home = tmp / "home"
        self.bin = tmp / "bin"
        self.state_file = tmp / "voice-state.json"
        self.model = self.home / ".local/share/whisper.cpp/ggml-small.bin"
        self.plugin = self.home / ".claude/channels/discord"
        self.cache = self.home / ".cache/boxdesk-discord/voice"
        self.config = self.home / ".config/boxdesk-discord/config.toml"

    def set(self, **changes):
        st = self.state()
        st.update(changes)
        self.state_file.write_text(json.dumps(st))

    def state(self) -> dict:
        return json.loads(self.state_file.read_text())

    def calls(self, tool: str) -> list[list[str]]:
        return [c[1:] for c in self.state().get("calls", []) if c[0] == tool]

    def leftovers(self) -> list[Path]:
        return list(self.cache.iterdir()) if self.cache.exists() else []


class _QuietServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        pass  # a client that hangs up early (the download limit) isn't news


class FakeDiscord:
    """Discord's REST API under /api/v10 and its CDN under /cdn/, both on one local server.

    Records every request (method, path, headers, JSON body). `fail` maps a route such as
    "POST /messages" to an HTTP status; `rate_limit_once` answers 429 once for a route.
    """

    def __init__(self):
        self.channels: dict[str, dict] = {}
        self.messages: dict[tuple[str, str], dict] = {}
        self.files: dict[str, bytes] = {}
        self.redirects: dict[str, str] = {}
        self.fail: dict[str, int] = {}
        self.rate_limit_once: set[str] = set()
        self.requests: list[dict] = []
        self.lock = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                path = urllib.parse.unquote(self.path)
                with fake.lock:
                    fake.requests.append({"method": self.command, "path": path, "headers": dict(self.headers),
                                          "body": json.loads(raw) if raw else None})
                status, body, headers = fake.route(self.command, path, self.headers)
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                data = body if isinstance(body, bytes) else (json.dumps(body).encode() if body is not None else b"")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PUT = do_DELETE = _handle

        self.server = _QuietServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.api = self.base + "/api/v10"
        self.cdn = self.base + "/cdn/"

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def route(self, method: str, path: str, headers) -> tuple[int, object, dict]:
        if path in self.redirects:
            return 302, b"", {"Location": self.redirects[path]}
        if not path.startswith("/api/v10/"):  # the CDN: no token expected or wanted
            return (200, self.files[path], {}) if path in self.files else (404, b"", {})
        if headers.get("Authorization") != f"Bot {TOKEN}":
            return 401, {"message": "401: Unauthorized", "code": 0}, {}
        parts = path[len("/api/v10/"):].split("/")  # channels, {chat}, ...
        chat, rest = parts[1], parts[2:]
        if method == "GET" and not rest:
            key = "GET /channel"
        elif method == "GET" and len(rest) == 2 and rest[0] == "messages":
            key = "GET /message"
        elif "reactions" in rest:
            key = f"{method} /reactions"
        elif method == "POST" and rest in (["typing"], ["messages"]):
            key = f"POST /{rest[0]}"
        else:
            return 404, {"message": "no such route"}, {}
        if key in self.rate_limit_once:
            self.rate_limit_once.discard(key)
            return 429, {"message": "You are being rate limited.", "retry_after": 0.05, "global": False}, {}
        if key in self.fail:
            return self.fail[key], {"message": "fake failure"}, {}
        if key == "GET /channel":
            return (200, self.channels[chat], {}) if chat in self.channels else (404, {"code": 10003}, {})
        if key == "GET /message":
            m = self.messages.get((chat, rest[1]))
            return (200, m, {}) if m else (404, {"code": 10008}, {})
        if key == "POST /messages":
            return 200, {"id": "777777777777777777", "channel_id": chat}, {}
        return 204, None, {}

    # what the tests read

    def api_calls(self, method: str | None = None, contains: str = "") -> list[dict]:
        return [r for r in self.requests if r["path"].startswith("/api/")
                and (method is None or r["method"] == method) and contains in r["path"]]

    def cdn_calls(self) -> list[dict]:
        return [r for r in self.requests if not r["path"].startswith("/api/")]

    def reactions(self) -> list[tuple[str, str]]:
        return [(r["method"], r["path"].split("/reactions/")[1].split("/")[0])
                for r in self.api_calls(contains="/reactions/")]

    def posts(self) -> list[dict]:
        return [r["body"] for r in self.api_calls("POST", "/messages")]


def voice_message(discord: FakeDiscord, *, message=VOICE_ID, chat=DM_CHAT, author=OWNER, flags=8192,
                  duration=14.2, size=77824, content_type="audio/ogg", url=None, content="") -> dict:
    """A message as Discord's GET /channels/{id}/messages/{id} returns it."""
    return {
        "id": message, "channel_id": chat, "type": 0, "content": content, "flags": flags,
        "author": {"id": author, "username": "shanab343"},
        "attachments": [{
            "id": CLIP_ID, "filename": "voice-message.ogg", "size": size, "content_type": content_type,
            "url": url or discord.base + CLIP_PATH, "proxy_url": discord.base + CLIP_PATH,
            "duration_secs": duration, "waveform": "AAAAAA==",
        }],
    }


def channel_tag(*, chat=DM_CHAT, message=VOICE_ID, user=OWNER, content="(attachment)",
                attachments="voice-message.ogg (audio/ogg, 76KB)", source="plugin:discord:discord") -> str:
    """A prompt as the plugin's channel event reaches UserPromptSubmit (spike S1)."""
    attrs = (f'source="{source}" chat_id="{chat}" message_id="{message}" user="shanab343" '
             f'user_id="{user}" ts="2026-12-01T21:45:00.000Z"')
    if attachments:
        attrs += f' attachment_count="1" attachments="{attachments}"'
    return f"<channel {attrs}>\n{content}\n</channel>"


def run_hook(module, prompt: str, argv=None) -> tuple[int, dict | None]:
    """Run the hook in-process, as Claude Code would: event JSON in, hook JSON out."""
    event = {"session_id": "s1", "transcript_path": "/dev/null", "cwd": "/tmp", "permission_mode": "auto",
             "hook_event_name": "UserPromptSubmit", "prompt": prompt}
    out = io.StringIO()
    code = module.main(argv or [], stdin=io.StringIO(json.dumps(event)), stdout=out)
    return code, (json.loads(out.getvalue()) if out.getvalue() else None)


def context(result: dict | None) -> str:
    assert result is not None, "the hook printed nothing"
    assert result["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    return result["hookSpecificOutput"]["additionalContext"]
