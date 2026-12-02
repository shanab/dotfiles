# hosts/boxai

boxai is Ubuntu 24.04 in a VM on the Proxmox host boxbox. It runs Ahmed's personal agents (Claude Code in herdr-core: Remote Control and the Discord butler). Everything installed and configured on it is declared here and in `../../nix/boxai.nix`. The VM itself and its first boot are in the private homelab repo (OpenTofu, `terraform/cloud-init/boxai.yaml`).

## Layers

| Layer | Declared in | Applied by |
|---|---|---|
| apt packages beyond the cloud image | `apt.txt` (baseline: `baseline/apt-manual.txt`) | `boxai apply apt` |
| CLI tools, dotfiles, user services | `../../nix/boxai.nix` and `../../nix/boxai/*.nix` (finance-tracker's units, the backup), `../../nix/common.nix` | `boxai apply home` |
| gh, hey, herdr, node, uv and the agent tools | `mise.toml`, `../../linux/mise/config.toml` | `boxai apply home` (runs `mise install`) |
| Claude Code policy, `~/.claude/CLAUDE.md`, `~/.ssh/config`, `~/.ssh/authorized_keys` | `claude/*.tmpl`, `ssh/*.tmpl` | `boxai apply private` |
| Claude Code plugins, skills, MCP servers | `../../linux/claude/setup` | `boxai apply claude` |
| Claude Code, herdr-core, Bun, mise | cloud-init installs them once; they update themselves (`hc update`, `bun upgrade`, `mise self-update`) | |
| Logins and secrets | Never here: see the homelab runbook `docs/boxai.md` | by hand |

`boxai status` reports drift: dotfiles changes not committed, apt packages installed by hand, tools found twice on PATH, files in `~/.local/bin` nobody owns, rendered files that differ, mise tools missing. `boxai plan <layer>` shows what `apply` would change.

## Private values

This repo is public, and boxai's policy and `CLAUDE.md` name home addresses. Templates carry `{{KEY}}` placeholders instead; `boxai apply private` fills them from `~/src/homelab/boxai/private.env` (the private homelab repo; keys in `private.env.example`) and refuses a template with a key it can't fill. `HOME` is always available. The renderer, `../../linux/bin/render-private`, is shared with the `boxdesk` tool.

`authorized_keys` decides who can log in, so `boxai apply private` refuses to install one with a line `ssh-keygen` can't read, or without Ahmed's own key (`homelab`, `OWNER_KEY` in `bin/boxai`). It keeps the previous file in `~/.local/state/boxai/backups/`, like every private file. If a login breaks anyway: the boxbox console (`qm terminal 103`).

## Files

| File | What |
|---|---|
| `bin/boxai` | The agent interface: `status`, `plan`, `apply`, `rollback` |
| `bin/boxai-agents-start` | Run by `boxai-agents.service` at boot: herdr-core, then the `rc` terminal and `discord-session start`. Safe to rerun |
| `bin/boxai-herdr-server` | Run by `herdr-server.service` (`../../nix/boxai/herdr.nix`): the herdr server boxdesk's herdr opens as the machine boxai. Restarting it ends its panes |
| `bin/finance-agent` | Starts Ahmed's finance agent: Claude Code in `~/src/finance-tracker`, resuming its last conversation (`--new` for a fresh one), in permission mode `default`. Its instructions and permissions are in that private repo (`CLAUDE.md`, `.claude/`). Linked by `../../nix/boxai/finance.nix` |
| `bin/hey-login` | HEY sign-in without a browser on boxai |
| `bin/boxdesk-unlock` | Unlocks boxdesk's disk while boxdesk waits for its passphrase at boot: connects to boxdesk's boot prompt (`Host boxdesk-boot` in `ssh/config.tmpl`, its host key pinned by `boxdesk-unlock trust`) with a key allowed only there. Ahmed runs it himself, from the phone. Linked by `../../nix/boxai/unlock.nix`; see `../boxdesk/unlock/README.md`. Tests: `bin/test_boxdesk_unlock.py` |
| `bin/boxai-backup` | The daily encrypted off-site backup, run by `boxai-backup.timer` at 07:30 (`../../nix/boxai/backup.nix`): restic to the Hetzner Storage Box (`Host storagebox`), with a checked copy of finance-tracker's database; on Sundays retention and `restic check`. Password in `~/.config/agent-secrets/restic.env`. Tests: `bin/test_boxai_backup.py` |
| `backup/includes.txt`, `backup/excludes.txt` | What the backup takes (under `$HOME`) and leaves out |
| `git/post-commit` | The hub hook: pushes each commit in `~/src/homelab` and `~/src/finance-tracker` to its bare hub in `~/git/`, never blocking the commit. Linked into both working copies' `.git/hooks` by `boxai apply home` (`../../nix/boxai/git.nix`); `boxai status` lists a missing link under `drift.hub_hooks` |
| `bin/boxai-notify` | One Discord DM to Ahmed from boxai's bot: finance-tracker's notices (`boxai-notify TITLE MESSAGE`), and a failed unit's journal tail, redacted (`boxai-notify@.service`, from `OnFailure=`). Tests: `bin/test_boxai_notify.py` |
| `env.sh` | PATH and environment for bash, sh, zsh and the agents (linked to `~/.config/shell/env.sh`) |
| `bashrc`, `profile`, `gitconfig` | `~/.bashrc`, `~/.profile`, `~/.config/git/config` |
| `mise.toml` | `~/.config/mise/config.toml` |
| `claude/managed-settings.json.tmpl` | Claude Code permission policy, hooks and auto mode rules, rendered to `/etc/claude-code/managed-settings.d/50-boxai.json` |
| `claude/CLAUDE.md.tmpl` | `~/.claude/CLAUDE.md` |
| `ssh/config.tmpl` | `~/.ssh/config` |
| `ssh/authorized_keys.tmpl` | `~/.ssh/authorized_keys`: every key boxai accepts. Public keys only, so they can live in this repo |
| `discord/` | The Discord companion: `discord-session` (the `discord` terminal's command line), the Claude Code hook, `boxai-discord.service` (`../../nix/boxai/discord.nix`). See `discord/README.md` |
| `discord/voice/`, `discord/hook/boxai-discord-voice` | Discord voice messages transcribed on boxai: a `UserPromptSubmit` hook and whisper.cpp (`../../nix/boxai/voice.nix`). See `discord/voice/README.md` |
