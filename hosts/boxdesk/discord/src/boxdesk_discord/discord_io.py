"""The Discord side: one gateway connection with the bot's token and no message intents,
DMs to the owners, and edits of earlier messages by id."""
import logging

import discord

from .config import Config, read_owners

log = logging.getLogger("boxdesk_discord")


def make_view(buttons) -> discord.ui.View | None:
    if not buttons:
        return None
    view = discord.ui.View(timeout=None)
    for custom_id, label in buttons:
        style = discord.ButtonStyle.danger if custom_id.startswith("bw:stop") else discord.ButtonStyle.secondary
        view.add_item(discord.ui.Button(custom_id=custom_id, label=label, style=style))
    return view


class Client(discord.Client):
    def __init__(self, cfg: Config):
        # No message intents: the companion needs interactions and REST only (spec section 7)
        super().__init__(intents=discord.Intents.none())
        self.cfg = cfg
        self.dm_channels: dict[str, int] = {}

    def owners(self) -> list[str]:
        return read_owners(self.cfg.access_file)

    async def dm(self, user_id: str) -> discord.DMChannel:
        if user_id in self.dm_channels:
            ch = self.get_channel(self.dm_channels[user_id])
            if isinstance(ch, discord.DMChannel):
                return ch
        user = await self.fetch_user(int(user_id))
        ch = await user.create_dm()
        self.dm_channels[user_id] = ch.id
        return ch


class DiscordSender:
    """core.Sender over the client. Raises when Discord isn't connected, so the core queues."""

    def __init__(self, client: Client):
        self.client = client

    async def post(self, text: str, buttons=None) -> list:
        if not self.client.is_ready():
            raise ConnectionError("not connected")
        refs = []
        for uid in self.client.owners():
            ch = await self.client.dm(uid)
            view = make_view(buttons)
            msg = await ch.send(text, view=view, allowed_mentions=discord.AllowedMentions.none())
            if view:
                view.stop()  # clicks are handled in on_interaction by custom id, not by this view
            refs.append([str(ch.id), str(msg.id)])
        return refs

    async def edit(self, refs: list, text: str, buttons=None) -> None:
        if not self.client.is_ready():
            raise ConnectionError("not connected")
        view = make_view(buttons) or discord.ui.View()  # an empty view removes the buttons
        for ch_id, msg_id in refs:
            msg = self.client.get_partial_messageable(int(ch_id)).get_partial_message(int(msg_id))
            await msg.edit(content=text, view=view)
        view.stop()
