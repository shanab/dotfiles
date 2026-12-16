"""boxdesk-discord: `run` (the service) and `doctor`."""
import argparse
import asyncio
import logging
import sys


async def _loop(every: float, fn, name: str) -> None:
    log = logging.getLogger("boxdesk_discord")
    while True:
        try:
            await fn()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("%s failed", name)
        await asyncio.sleep(every)


async def run(cfg) -> None:
    import discord
    from discord import app_commands

    from . import commands
    from .config import read_token
    from .core import Companion, ShellSessionRunner
    from .discord_io import Client, DiscordSender
    from .herdr import Herdr

    log = logging.getLogger("boxdesk_discord")
    client = Client(cfg)
    tree = app_commands.CommandTree(client)
    core = Companion(cfg, Herdr(), DiscordSender(client), ShellSessionRunner(cfg.session_cmd))
    commands.setup(tree, core)
    synced = asyncio.Event()

    # Dormant until the session runs under discord-session: before that, no Discord connection,
    # no commands, no notices, so installing the companion changes nothing for a session it didn't start.
    if not await core.active():
        log.info("dormant: %s wasn't started by discord-session", cfg.terminal)
        while not await core.active():
            await asyncio.sleep(cfg.timing.watchdog_every_s)
        log.info("%s now runs under discord-session; starting", cfg.terminal)

    @client.event
    async def on_ready():
        log.info("connected as %s", client.user)
        if not synced.is_set():
            names = [c.name for c in await tree.sync()]
            log.info("commands registered: %s", ", ".join(names))
            synced.set()

    @client.event
    async def on_interaction(inter: discord.Interaction):
        await commands.on_button(core, inter)

    t = cfg.timing
    tasks = [
        asyncio.create_task(_loop(t.spool_poll_s, core.tick_spool, "spool")),
        asyncio.create_task(_loop(t.herdr_poll_s, core.tick_herdr, "herdr")),
        asyncio.create_task(_loop(t.watchdog_every_s, core.tick_watchdog, "watchdog")),
    ]
    try:
        async with client:
            await client.start(read_token(cfg.token_file))
    finally:
        for task in tasks:
            task.cancel()


def main(argv: list[str] | None = None) -> int:
    from .config import load

    p = argparse.ArgumentParser(prog="boxdesk-discord", description="Discord companion for boxdesk's Claude session")
    p.add_argument("--config", help="config file (default ~/.config/boxdesk-discord/config.toml)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run", help="run the companion (the systemd service does this)")
    d = sub.add_parser("doctor", help="check the companion's setup")
    d.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    cfg = load(args.config)
    if args.cmd == "doctor":
        from .doctor import main as doctor

        return doctor(cfg, as_json=args.json)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s", stream=sys.stderr)
    logging.getLogger("discord").setLevel(logging.WARNING)
    asyncio.run(run(cfg))
    return 0


if __name__ == "__main__":
    sys.exit(main())
