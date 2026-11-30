# linux/

User config for my Linux desktop, boxdesk (stock [Omarchy](https://omarchy.org) on Arch). The Mac's `stow .` skips this folder (`.stowrc`).

On boxdesk, Home Manager links the files that can be links, and the setup scripts install the rest. The Nix config that does the linking lives in my homelab repo for now.

| Path | What | Applied by |
|---|---|---|
| `mise/config.toml` | Agent tools: playwright-cli, chrome-devtools, markitdown, pandoc. Browsers use Omarchy's Chromium | Home Manager link to `~/.config/mise/config.toml`; `omarchy update` keeps them current |
| `bin/obsidian-cli` | Obsidian CLI client. Arch's `obsidian <command>` doesn't reach the running app | Home Manager link to `~/.local/bin/obsidian-cli` |
| `claude/setup` | Claude Code: Anthropic's document and example skills, context7 and draw.io MCP servers, playwright-cli, chrome-devtools-cli and herdr skills, herdr status hooks | Run by hand; safe to rerun |
| `obsidian/setup-vault <folder>` | Makes a folder an Obsidian vault with the Mac's plugins (Git, HTML Reader, VSCode Editor, CSV Lite, Drawio) and settings, Omarchy theme | Run by hand per vault; safe to rerun |
| `ghostty/config`, `ghostty/linux.conf` | The terminal: `config` loads the Mac's `../ghostty/config` (Catppuccin Mocha, JetBrains Mono), then `linux.conf` (font size in 96-dpi points, Omarchy's I/O backend, copy and paste keys). Ghostty loads includes after the file itself, so Linux changes live in the second include | Home Manager link to `~/.config/ghostty/config`, plus `../ghostty/themes` |
| `zed/settings.json`, `zed/setup` | Zed settings from the Mac, then omazed for the Omarchy theme | `zed/setup` once; Zed and omazed own the file after that |

Shared with the Mac rather than copied: `../herdr/config.toml`, `../herdr/herdr-pick` and `../ghostty/themes` (and `../ghostty/config`, loaded by `ghostty/config` here), linked on boxdesk by Home Manager.

Not here on purpose: the coding agents themselves (Omarchy's mise config declares claude, codex, opencode and others), system packages (a pacman meta-package in the homelab repo), and anything private. This repo is public.
