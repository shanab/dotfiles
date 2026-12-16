"""Slash commands (/status, /stop, /screen, /restart) and the companion's buttons (ids start with bw:).

Only the owners (the plugin's allowFrom, re-read on each use) may use them; anyone else gets
"Not authorized." Replies are ephemeral. Buttons whose id doesn't start with bw: belong to the
plugin (perm:...) and are left alone, so the two connections never answer each other's clicks.
"""
import asyncio
import logging
import time

import discord
from discord import app_commands

from .config import read_owners
from .core import Companion

log = logging.getLogger("boxdesk_discord")

COMMANDS = ("status", "stop", "screen", "restart")
_version_cache: dict = {}


async def claude_version() -> str | None:
    hit = _version_cache.get("v")
    if hit and time.time() - hit[1] < 600:
        return hit[0]
    try:
        proc = await asyncio.create_subprocess_exec("claude", "--version", stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.DEVNULL)
        out, _ = await asyncio.wait_for(proc.communicate(), 10)
        v = out.decode().split()[0] if out else None
    except (OSError, asyncio.TimeoutError, IndexError):
        v = None
    _version_cache["v"] = (v, time.time())
    return v


def authorized(core: Companion, inter: discord.Interaction, what: str) -> bool:
    if str(inter.user.id) in read_owners(core.cfg.access_file):
        return True
    log.warning("denied %s for user %s", what, inter.user.id)
    return False


async def deny(inter: discord.Interaction) -> None:
    await inter.response.send_message("Not authorized.", ephemeral=True)


def restart_view(fresh: bool) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    cid, label = ("bw:restart:fresh", "Restart fresh") if fresh else ("bw:restart:resume", "Restart, keep the conversation")
    view.add_item(discord.ui.Button(custom_id=cid, label=label, style=discord.ButtonStyle.danger))
    return view


def setup(tree: app_commands.CommandTree, core: Companion) -> None:
    dm_only = dict(guilds=False, dms=True, private_channels=False)

    @tree.command(name="status", description="boxdesk: the Discord session's state and current turn")
    @app_commands.allowed_contexts(**dm_only)
    @app_commands.allowed_installs(guilds=True, users=False)
    async def status(inter: discord.Interaction):
        if not authorized(core, inter, "/status"):
            return await deny(inter)
        await inter.response.defer(ephemeral=True, thinking=True)
        await inter.followup.send(await core.status_text(await claude_version()), ephemeral=True)

    @tree.command(name="stop", description="boxdesk: stop the current turn (presses the stop key)")
    @app_commands.allowed_contexts(**dm_only)
    @app_commands.allowed_installs(guilds=True, users=False)
    async def stop(inter: discord.Interaction):
        if not authorized(core, inter, "/stop"):
            return await deny(inter)
        await inter.response.defer(ephemeral=True, thinking=True)
        await inter.followup.send(await core.stop_turn(), ephemeral=True)

    @tree.command(name="screen", description="boxdesk: the session's terminal screen")
    @app_commands.describe(lines="How many lines (default 25, at most 60)")
    @app_commands.allowed_contexts(**dm_only)
    @app_commands.allowed_installs(guilds=True, users=False)
    async def screen(inter: discord.Interaction, lines: app_commands.Range[int, 1, 60] | None = None):
        if not authorized(core, inter, "/screen"):
            return await deny(inter)
        await inter.response.defer(ephemeral=True, thinking=True)
        await inter.followup.send(await core.screen_text(lines), ephemeral=True)

    @tree.command(name="restart", description="boxdesk: restart the Discord session (asks first)")
    @app_commands.describe(fresh="Start a new conversation instead of resuming this one")
    @app_commands.allowed_contexts(**dm_only)
    @app_commands.allowed_installs(guilds=True, users=False)
    async def restart(inter: discord.Interaction, fresh: bool = False):
        if not authorized(core, inter, "/restart"):
            return await deny(inter)
        what = "a fresh session" if fresh else "the same conversation"
        view = restart_view(fresh)
        await inter.response.send_message(f"Restart the Discord session with {what}?", view=view, ephemeral=True)
        view.stop()  # the click is handled in on_button by its id


async def on_button(core: Companion, inter: discord.Interaction) -> None:
    """Component interactions. Ours start with bw:; everything else is ignored, unanswered."""
    cid = (inter.data or {}).get("custom_id") or ""
    if inter.type != discord.InteractionType.component or not cid.startswith("bw:"):
        return
    if not authorized(core, inter, cid):
        return await deny(inter)
    if cid == "bw:screen":
        await inter.response.defer(ephemeral=True, thinking=True)
        await inter.followup.send(await core.screen_text(None), ephemeral=True)
    elif cid == "bw:stop":
        await inter.response.defer(ephemeral=True, thinking=True)
        await inter.followup.send(await core.stop_turn(), ephemeral=True)
    elif cid in ("bw:restart:resume", "bw:restart:fresh"):
        fresh = cid.endswith("fresh")
        await inter.response.edit_message(content="♻️ Restarting…", view=None)
        resume = None if fresh else core.tracker.session_id
        asyncio.create_task(core.restart("you asked" + (" for a fresh session" if fresh else ""), resume, manual=True))
    else:
        await inter.response.send_message("This button is from an older version; it does nothing now.",
                                          ephemeral=True)
