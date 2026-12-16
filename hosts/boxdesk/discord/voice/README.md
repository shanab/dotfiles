# Discord voice messages on boxdesk

Ahmed records a voice message to the `boxdesk` bot. A 🎧 reaction appears, then a reply "🎧 Heard: <his words>", and Claude answers as if he had typed them. If it fails, he gets ⚠ and Claude says why in one line. Design: homelab `docs/discord-voice-spec.md`.

## Files

| File | What |
|---|---|
| `voice/transcribe.py` | `transcribe(path) -> (text, seconds)`: ffmpeg to 16 kHz mono WAV, cut at `max_seconds`, then `whisper-cli`; one clip at a time; children get no secrets |
| `hook/boxdesk-discord-voice` | The Claude Code `UserPromptSubmit` hook: checks the message with Discord's API, reacts, downloads, transcribes, posts "Heard", hands Claude the words |
| `tests/voice/` | pytest, offline: fake `ffmpeg`, `whisper-cli` and Discord (API and CDN on 127.0.0.1) |
| `../../../nix/boxdesk/voice.nix` | `whisper-cpp` without SDL, `ffmpeg-headless`, the `ggml-small` model, the hook's link in `~/.local/bin` |
| `../claude/managed-settings.json.tmpl` | Registers the hook (`hooks.UserPromptSubmit`, `timeout: 180`) for every session |

## How it works

1. Claude Code runs the hook before every prompt. A prompt that doesn't start with the Discord plugin's `<channel …>` tag, or lists no `audio/` attachment, gets no output and no API call (about 50 ms of Python).
2. Otherwise it reads the bot token and `access.json` from the plugin's folder (`$DISCORD_STATE_DIR`, default `~/.claude/channels/discord`), and asks Discord for the message and its channel. It goes on only if the author is in `allowFrom`, the chat is the author's DM or a channel in `groups`, the message has Discord's voice-message flag (8192), and it has one `audio/*` attachment. Anything else is left to Claude, as before.
3. It refuses clips over `max_seconds` (by `duration_secs`) or 25 MB, and URLs outside `cdn.discordapp.com` and `media.discordapp.net`, before downloading.
4. 🎧, "typing…", download into a fresh 700 folder under `~/.cache/boxdesk-discord/voice/`, transcribe, delete the folder.
5. "🎧 Heard: …" as a reply (at most 1,900 characters, mentions off), 🎧 removed, `additionalContext` for Claude. On failure: ⚠ and a reason.

The token goes only to `discord.com`, never to the CDN, a redirect, a log or a child process. The hook always exits 0, and stops itself at 170 s, before Claude Code's 180 s timeout would drop its output.

## Install

```bash
boxdesk plan home && boxdesk apply home        # packages, model (465 MiB) and ~/.local/bin/boxdesk-discord-voice
boxdesk plan private && boxdesk apply private  # registers the hook in the managed policy
boxdesk status | jq .voice                   # {"ok": true, "missing": [], ...}
```

Home first: a policy that names a hook that isn't there yet makes every prompt show a hook error. Running sessions pick the policy change up without a restart (the settings file watcher; checked 2026-12-01 on 2.1.331).

## Configuration

All optional, in `~/.config/boxdesk-discord/config.toml`:

```toml
[voice]
model = "~/.local/share/whisper.cpp/ggml-small.bin"
language = "en"         # whisper's code; "auto" detects it per message
threads = 4             # boxdesk has 4 cores
max_seconds = 300       # 1 to 600; 300 s of speech takes about 60 s here
show_transcript = true  # the "🎧 Heard: …" reply
```

A bad value falls back to its default; `--check` lists it under `config_problems`.

## Check and debug

```bash
boxdesk-discord-voice --check     # JSON: ok, missing, config_problems, tool paths, model, language
```

The hook logs to stderr, without message text: one line per voice message (length, time taken, or the reason it failed). Claude Code shows a hook's stderr only in its debug log (`claude --debug`).

## Tests

From `hosts/boxdesk/discord`:

```bash
uv run --no-project --with pytest pytest -q tests/voice
```
