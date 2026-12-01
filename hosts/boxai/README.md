# hosts/boxai

boxai is Ubuntu 24.04 in a VM on the Proxmox host boxbox. It runs Ahmed's personal agents (Claude Code in herdr-core: Remote Control and the Discord butler). Everything installed and configured on it is declared here and in `../../nix/boxai.nix`. The VM itself and its first boot are in the private homelab repo (OpenTofu, `terraform/cloud-init/boxai.yaml`).

## Layers

| Layer | Declared in | Applied by |
|---|---|---|
| apt packages beyond the cloud image | `apt.txt` (baseline: `baseline/apt-manual.txt`) | `boxai apply apt` |
| CLI tools, dotfiles, user services | `../../nix/boxai.nix`, `../../nix/common.nix` | `boxai apply home` |
| gh, hey, node, uv and the agent tools | `mise.toml`, `../../linux/mise/config.toml` | `boxai apply home` (runs `mise install`) |
| Claude Code policy, `~/.claude/CLAUDE.md`, `~/.ssh/config` | `claude/*.tmpl`, `ssh/config.tmpl` | `boxai apply private` |
| Claude Code plugins, skills, MCP servers | `../../linux/claude/setup` | `boxai apply claude` |
| Claude Code, herdr-core, Bun, mise | cloud-init installs them once; they update themselves (`hc update`, `bun upgrade`, `mise self-update`) | |
| Logins and secrets | Never here: see the homelab runbook `docs/boxai.md` | by hand |

`boxai status` reports drift: dotfiles changes not committed, apt packages installed by hand, tools found twice on PATH, files in `~/.local/bin` nobody owns, rendered files that differ, mise tools missing. `boxai plan <layer>` shows what `apply` would change.

## Private values

This repo is public, and boxai's policy and `CLAUDE.md` name home addresses. Templates carry `{{KEY}}` placeholders instead; `boxai apply private` fills them from `~/src/homelab/boxai/private.env` (the private homelab repo; keys in `private.env.example`) and refuses a template with a key it can't fill. `HOME` is always available.

## Files

| File | What |
|---|---|
| `bin/boxai` | The agent interface: `status`, `plan`, `apply`, `rollback` |
| `bin/boxai-agents-start` | Run by `boxai-agents.service` at boot: herdr-core, then the `rc` and `discord` terminals. Safe to rerun |
| `bin/hey-login` | HEY sign-in without a browser on boxai |
| `env.sh` | PATH and environment for bash, sh, zsh and the agents (linked to `~/.config/shell/env.sh`) |
| `bashrc`, `profile`, `gitconfig` | `~/.bashrc`, `~/.profile`, `~/.config/git/config` |
| `mise.toml` | `~/.config/mise/config.toml` |
| `claude/managed-settings.json.tmpl` | Claude Code permission policy, hooks and auto mode rules, rendered to `/etc/claude-code/managed-settings.d/50-boxai.json` |
| `claude/CLAUDE.md.tmpl` | `~/.claude/CLAUDE.md` |
| `ssh/config.tmpl` | `~/.ssh/config` |
