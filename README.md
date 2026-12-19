# Dotfiles

Personal dotfiles for macOS (ARM64), applied with GNU Stow, and for my Linux machines, applied with Home Manager: the desktop boxdesk (stock [Omarchy](https://omarchy.org)), where the agents also run. The agent VM boxai (Ubuntu) retired on 2026-12-19; its never-enabled backup code stays in `hosts/boxai/` and `nix/boxai/backup.nix`.

## Linux (boxdesk)

Stow on the Mac skips these (`.stowrc`).

| Path | What |
|---|---|
| `flake.nix`, `flake.lock` | Home Manager configuration `shanab@boxdesk` (nixpkgs 26.05) |
| `nix/common.nix` | Shared: the user, Nix housekeeping, CLI tools no other owner provides |
| `nix/boxdesk.nix` | What boxdesk links and installs: Omarchy overrides, shared configs (herdr, Ghostty themes), `linux/` files, user services |
| `nix/boxdesk/` | One module per feature, imported by `nix/boxdesk.nix`. `herdr.nix`: the ssh-tpm-agent socket |
| `hosts/boxai/` | Only boxai's backup code (restic to a Storage Box, never enabled), kept for a later decision |
| `omarchy/` | boxdesk's Omarchy overrides: Hyprland, the Omarchy bar and menu, uwsm, foot, bashrc |
| `hosts/boxdesk/` | The `boxdesk` tool (`status`, `plan`, `apply`, `rollback`), the pacman meta-package that lists the apps I added, the install baseline |
| `linux/` | Agent tools, Claude Code setup, Obsidian vault setup, Ghostty and Zed settings ([README](linux/README.md)) |

On boxdesk: `boxdesk plan home`, then `boxdesk apply home`.

This repo is public. `.githooks/pre-push` stops a push whose new lines look private (home network or Tailscale addresses, keys, tokens, work). Turn it on once per clone: `git config core.hooksPath .githooks`. Files that need private values are templates (`*.tmpl`) with `{{KEY}}` placeholders, filled on the machine from a file outside this repo.

## Prerequisites

- macOS with ARM64 architecture
- Homebrew installed and updated

## Installation

### 1. Install Required Tools

```bash
# Clone this repository first
git clone <your-repo-url> ~/projects/dotfiles
cd ~/projects/dotfiles

# Install all dependencies at once
brew bundle
```

### 2. Setup Dotfiles

```bash
# Create symlinks using stow
stow .
```

### 3. Post-Installation Setup

#### Shell Configuration

```bash
# Change default shell (choose one)
chsh -s $(which fish)  # For fish
chsh -s $(which zsh)   # For zsh
```

#### Start Services

```bash
# Start sketchybar
brew services start sketchybar
```

## Tools Included

- **Shells**: Fish, Zsh with Starship prompt
- **Terminal**: Kitty, WezTerm, Ghostty configurations
- **Editor**: Neovim with LazyVim
- **Multiplexers**: Tmux, Zellij
- **Window Management**: Aerospace
- **System**: SketchyBar

## Usage

After installation, restart your terminal or source your shell configuration. Most tools will be automatically configured through the symlinked dotfiles.

## Troubleshooting

- Ensure all Homebrew packages are installed successfully
- Check that services are running: `brew services list`
