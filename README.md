# Dotfiles

Personal dotfiles for macOS (ARM64), applied with GNU Stow, and for my Linux machines, applied with Home Manager: the desktop boxdesk (stock [Omarchy](https://omarchy.org)) and the agent VM boxai (Ubuntu 24.04).

## Linux (boxdesk, boxai)

Stow on the Mac skips these (`.stowrc`).

| Path | What |
|---|---|
| `flake.nix`, `flake.lock` | Home Manager configurations `shanab@boxdesk` and `shanab@boxai` (nixpkgs 26.05) |
| `nix/common.nix` | Both machines: the user, Nix housekeeping, CLI tools no other owner provides |
| `nix/boxdesk.nix` | What boxdesk links and installs: Omarchy overrides, shared configs (herdr, Ghostty themes), `linux/` files, user services |
| `nix/boxai.nix` | What boxai links and installs: the tools Omarchy gives boxdesk, zsh, the Mac's nvim, starship and atuin configs, the agents' service |
| `nix/boxai/`, `nix/boxdesk/` | One module per feature, imported by the machine's file. `herdr.nix`: boxai's herdr server for boxdesk's herdr, and boxdesk's ssh-tpm-agent socket |
| `hosts/boxai/` | The `boxai` tool, apt list, mise tools, shell files, templates for the private files ([README](hosts/boxai/README.md)) |
| `omarchy/` | boxdesk's Omarchy overrides: Hyprland, the Omarchy bar and menu, uwsm, foot, bashrc |
| `hosts/boxdesk/` | The `boxdesk` tool (`status`, `plan`, `apply`, `rollback`), the pacman meta-package that lists the apps I added, the install baseline |
| `linux/` | Agent tools, Claude Code setup, Obsidian vault setup, Ghostty and Zed settings ([README](linux/README.md)) |

On boxdesk: `boxdesk plan home`, then `boxdesk apply home`. On boxai: `boxai plan home`, then `boxai apply home` (and `apt`, `private`, `claude`).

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
- **History**: Atuin for shell history sync

## Usage

After installation, restart your terminal or source your shell configuration. Most tools will be automatically configured through the symlinked dotfiles.

## Troubleshooting

- Ensure all Homebrew packages are installed successfully
- Check that services are running: `brew services list`
