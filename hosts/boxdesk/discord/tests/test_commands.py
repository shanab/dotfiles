"""Button handling and owner checks, with fake interactions (no gateway)."""
import types

import discord
import pytest
from discord_support import FakeHerdr, FakeRunner, FakeSender, run

from boxdesk_discord import commands
from boxdesk_discord.core import Companion


class Response:
    def __init__(self):
        self.calls = []

    async def send_message(self, *a, **kw):
        self.calls.append(("send", a, kw))

    async def defer(self, **kw):
        self.calls.append(("defer", (), kw))

    async def edit_message(self, **kw):
        self.calls.append(("edit", (), kw))


class Followup:
    def __init__(self):
        self.sent = []

    async def send(self, text, **kw):
        self.sent.append((text, kw))


def inter(custom_id, user=42):
    return types.SimpleNamespace(type=discord.InteractionType.component, data={"custom_id": custom_id},
                                 user=types.SimpleNamespace(id=user), response=Response(), followup=Followup())


@pytest.fixture
def core(cfg):
    return Companion(cfg, FakeHerdr(), FakeSender(), FakeRunner())


def test_should_leave_plugin_buttons_unanswered(core):
    i = inter("perm:allow:abcde")
    run(commands.on_button(core, i))
    assert i.response.calls == [] and i.followup.sent == []


def test_should_say_not_authorized_when_not_owner(core, caplog):
    i = inter("bw:screen", user=7)
    run(commands.on_button(core, i))
    assert i.response.calls[0][1] == ("Not authorized.",) and i.response.calls[0][2] == {"ephemeral": True}
    assert "denied bw:screen for user 7" in caplog.text
    assert core.herdr.calls == []


def test_should_show_screen_ephemerally_when_owner_clicks(core):
    i = inter("bw:screen")
    run(commands.on_button(core, i))
    assert i.response.calls[0][0] == "defer" and i.followup.sent[0][1] == {"ephemeral": True}
    assert "line 2" in i.followup.sent[0][0]


def test_should_interrupt_when_owner_clicks_stop(core):
    run(commands.on_button(core, inter("bw:stop")))
    assert ("interrupt", "discord") in core.herdr.calls


def test_should_restart_with_resume_when_confirmed(core):
    core.tracker.session_id = "9dbccec0-2c0a-4b3a-aa98-081402022431"

    async def go():
        await commands.on_button(core, inter("bw:restart:resume"))
        await __import__("asyncio").sleep(0.05)

    run(go())
    assert core.runner.calls == ["9dbccec0-2c0a-4b3a-aa98-081402022431"]
    assert core.watch.pending_back is not None


def test_should_restart_fresh_when_fresh_confirmed(core):
    async def go():
        await commands.on_button(core, inter("bw:restart:fresh"))
        await __import__("asyncio").sleep(0.05)

    run(go())
    assert core.runner.calls == [None]


def test_should_reread_owners_on_each_use(core, cfg):
    open(cfg.access_file, "w").write('{"allowFrom": []}')
    i = inter("bw:screen")
    run(commands.on_button(core, i))
    assert i.response.calls[0][1] == ("Not authorized.",)
