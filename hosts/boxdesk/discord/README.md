# hosts/boxdesk/discord

The Discord companion for the Claude Code session in the herdr-core terminal `discord` on boxdesk. Design: homelab `docs/discord-companion-spec.md`. Ahmed DMs the `boxdesk` bot; the official plugin (`discord@claude-plugins-official`) carries the chat and the 🔐 approvals. The companion adds the rest: a DM whenever the session waits in the terminal, a failed or silent turn, a restart after a crash, and `/status`, `/stop`, `/screen`, `/restart`.

## Pieces

| Piece | What |
|---|---|
| `session/discord-session` | Owns the session's command line: `--channels`, `--settings claude-settings.json`, `--append-system-prompt-file discord-instructions.md`, `--permission-mode auto`, `--disallowedTools AskUserQuestion EnterPlanMode ExitPlanMode`, and `--resume <id>` after a crash. Starts the terminal with the label `boxdesk.launcher=discord-session` |
| `session/claude-settings.json` | For this session only: turns the plugin on, and runs the hook on every event (timeout 5 s) |
| `session/discord-instructions.md` | Appended to the system prompt: Ahmed reads Discord, not the terminal |
| `hook/boxdesk-discord-hook` | Stdlib only. One line per hook event in `~/.local/state/boxdesk-discord/spool.jsonl` (short, redacted summaries; rotates at 5 MB). On `Stop` of a turn that came from Discord without a reply after the last tool call, it tells Claude to reply (once) |
| `src/boxdesk_discord/` | The service: reads the spool, watches the terminal through `hc`, posts to the DM, answers the commands, restarts the session when it dies |
| `config.toml` | `~/.config/boxdesk-discord/config.toml`: timings and limits, no secrets |
| `tests/` | pytest, offline: hook records and the reply rule, spool, turns, watchdog, the core against a fake `hc` and a fake Discord, `discord-session` against a fake `hc` |

`../../nix/boxdesk/discord.nix` builds the service from the store (discord.py from nixpkgs; the tests run in the build, so `boxdesk plan home` fails when one fails), links the scripts and settings, and declares `boxdesk-discord.service`.

## How it behaves

- **Dormant until the session runs under `discord-session`.** While the terminal `discord` lacks the launcher label, the service doesn't connect to Discord at all. Installing it changes nothing for a session started another way.
- **Notices** go to every user in the plugin's `allowFrom` (re-read each time): "⏳ boxdesk is waiting in the terminal" (a dialog the plugin can't relay, or an approval while the plugin is down) with the screen and Show screen / Stop turn buttons, "⚠️ The turn failed", usage-limit notices, "📝 Claude finished without replying" with its last message, and "♻️ Restarting" / "✅ Back".
- **Watchdog**, every 15 s: claude gone for 30 s or the plugin's `bun server.ts` gone for 60 s means `discord-session restart --resume <last id>`. After 3 restarts in 30 minutes it stops and says so; `/restart` re-arms it. `discord-session stop` leaves a marker that keeps it from restarting.
- **Commands** in the bot's DM, for the owners only, answered ephemerally. `/restart` asks with a button first. The companion's buttons have ids starting with `bw:`; it never answers the plugin's `perm:` buttons, and the plugin ignores `bw:`.

## Operations

```bash
systemctl --user status boxdesk-discord
journalctl --user -u boxdesk-discord -n 50
boxdesk-discord doctor                       # token and access files, hc, terminal, plugin, hooks, commands, service
discord-session start | restart [--resume <id> | --fresh] | stop | command
```

### Watching it in Herdr

While Herdr is running, a workspace labeled **discord** always shows the session.
`boxdesk-discord-workspace.service` (`nix/boxdesk/agents.nix`) checks every 10 s. If no viewer
is live, it closes every workspace labeled discord (after a reboot Herdr restores them as dead
shells) and opens a new one, without taking focus. It never starts Herdr.

The pane runs `boxdesk-discord-view` (`hosts/boxdesk/bin/`). It attaches to the terminal named
`discord`, follows it to its next terminal when `discord-session` replaces it, and waits for the
session if it isn't up. Ctrl+\ detaches and Enter attaches again. Closing the workspace brings it back
within 10 s; `systemctl --user stop boxdesk-discord-workspace` stops that until the next login.
To test against a throwaway terminal, set `BOXDESK_DISCORD_TERMINAL` and `BOXDESK_DISCORD_PIDFILE`.

## Tests

```bash
cd hosts/boxdesk/discord && uv run --with 'discord.py>=2.4,<3' --with pytest pytest -q    # quick, outside Nix
boxdesk plan home                                                                         # the same tests, in the Nix build
```

## Security

No listening socket: outbound TLS to Discord only. The token is read from the plugin's `.env` (600) and never logged or put on a command line. Only `allowFrom` users can run anything; others get "Not authorized." and a log line. Everything shown is redacted (`redact.py`) and cut to Discord's 2,000 characters. Nothing the companion receives goes into Claude's conversation. The state directory is 700, its files 600.
