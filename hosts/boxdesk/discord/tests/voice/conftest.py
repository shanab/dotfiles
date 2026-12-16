"""Fixtures for the voice tests: a fake HOME with the plugin's files, fake ffmpeg and
whisper-cli on PATH, and a fake Discord on 127.0.0.1. Helpers live in voice_support.py."""

from __future__ import annotations

import json
import sys

import pytest

from voice_support import (CLIP_BYTES, CLIP_PATH, DM_CHAT, GUILD_CHAT, HERE, OWNER, TOKEN, VOICE_ID,
                           FakeDiscord, Fakes, load_hook, voice_message)


@pytest.fixture
def fakes(tmp_path, monkeypatch) -> Fakes:
    f = Fakes(tmp_path)
    f.home.mkdir()
    f.bin.mkdir()
    f.state_file.write_text("{}")
    f.model.parent.mkdir(parents=True)
    f.model.write_bytes(b"model")
    f.plugin.mkdir(parents=True, mode=0o700)
    (f.plugin / ".env").write_text(f"DISCORD_BOT_TOKEN={TOKEN}\n")
    (f.plugin / "access.json").write_text(json.dumps({
        "dmPolicy": "allowlist", "allowFrom": [OWNER],
        "groups": {GUILD_CHAT: {"requireMention": False, "allowFrom": []}}, "pending": {}}))
    for tool in ("ffmpeg", "whisper-cli"):
        path = f.bin / tool
        # The state file's name is in the wrapper: the hook gives its children almost no environment
        path.write_text(f'#!/bin/sh\nFAKE_VOICE_STATE="{f.state_file}" exec "{sys.executable}" '
                        f'"{HERE / "voice_fakes.py"}" {tool} "$@"\n')
        path.chmod(0o755)
    monkeypatch.setenv("HOME", str(f.home))
    monkeypatch.setenv("PATH", f"{f.bin}:/usr/bin:/bin")
    for var in ("DISCORD_BOT_TOKEN", "DISCORD_STATE_DIR"):
        monkeypatch.delenv(var, raising=False)
    return f


@pytest.fixture
def discord(monkeypatch):
    fake = FakeDiscord()
    yield fake
    fake.close()


@pytest.fixture
def hook(fakes, discord, monkeypatch):
    """The hook module, talking to the fake Discord, with a DM and a voice message in it."""
    module = load_hook()
    monkeypatch.setattr(module, "API", discord.api)
    monkeypatch.setattr(module, "CDN", (discord.cdn,))
    discord.channels[DM_CHAT] = {"id": DM_CHAT, "type": 1, "recipients": [{"id": OWNER, "username": "shanab343"}]}
    discord.channels[GUILD_CHAT] = {"id": GUILD_CHAT, "type": 0, "guild_id": "666666666666666666"}
    discord.messages[(DM_CHAT, VOICE_ID)] = voice_message(discord)
    discord.files[CLIP_PATH] = CLIP_BYTES
    return module


