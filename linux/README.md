# linux/

User config for my Linux machines: the desktop boxdesk (stock [Omarchy](https://omarchy.org) on Arch) and the agent VM boxai (Ubuntu). The Mac's `stow .` skips this folder (`.stowrc`).

Home Manager (`../flake.nix`, `../nix/boxdesk.nix`, `../nix/boxai.nix`) links the files that can be links, and the setup scripts install the rest.

| Path | What | Applied by |
|---|---|---|
| `mise/config.toml` | Agent tools: playwright-cli, chrome-devtools, markitdown, pandoc; the Rust toolchain (rustup stable). Browsers use Omarchy's Chromium | Home Manager link to `~/.config/mise/config.toml`; `omarchy update` keeps them current |
| `bin/obsidian-cli` | Obsidian CLI client. Arch's `obsidian <command>` doesn't reach the running app | Home Manager link to `~/.local/bin/obsidian-cli` |
| `bin/render-private` | Fills `{{KEY}}` templates with private values from the homelab repo; refuses unknown keys, broken JSON and a broken `authorized_keys`. Tests: `bin/test_render_private.py` | Run by `boxai apply private` and `boxdesk apply private` |
| `claude/setup` | Claude Code: Anthropic's document and example skills, context7 and draw.io MCP servers, playwright-cli, chrome-devtools-cli and herdr skills, herdr status hooks (where herdr is installed), the HEY skill and plugin | `boxai apply claude` on boxai; by hand on boxdesk; safe to rerun |
| `claude/brain-hooks` | The second brain's Claude Code hooks (SessionStart brief, SessionEnd/PreCompact capture via `brain hook …`) and its permissions, merged into `~/.claude/settings.json`. The vault, CLI, global CLAUDE.md, skills and timers are in `../nix/boxdesk/brain.nix` | Run by `claude/setup` where `~/.local/bin/brain` exists; safe to rerun |
| `obsidian/setup-vault <folder>` | Makes a folder an Obsidian vault with the Mac's plugins (Git, HTML Reader, VSCode Editor, CSV Lite, Drawio) and settings, Omarchy theme | Run by hand per vault; safe to rerun |
| `ghostty/config`, `ghostty/linux.conf` | The terminal: `config` loads the Mac's `../ghostty/config` (Catppuccin Mocha, JetBrains Mono), then `linux.conf` (font size in 96-dpi points, Omarchy's I/O backend, copy and paste keys). Ghostty loads includes after the file itself, so Linux changes live in the second include | Home Manager link to `~/.config/ghostty/config`, plus `../ghostty/themes` |
| `zsh/zshenv`, `zsh/zshrc`, `zsh/common.zsh` | zsh. `common.zsh` holds what every Linux machine shares, from the Mac's `../zsh/.zshrc` without the work and Homebrew parts: the git and eza aliases (`l`), `cx`/`fcd`/`fv`, the autosuggestion keys, direnv. `zshrc` is boxai's (starship, zoxide, autosuggestions, then `common.zsh`); `zshenv` sources the host's `~/.config/shell/env.sh`. boxdesk's is `../omarchy/zshrc`: Omarchy's omarchy-zsh, then `common.zsh` | Home Manager links on boxai (`~/.zshenv`, `~/.config/zsh/.zshrc`); boxdesk links `~/.zshrc`, started from `~/.bashrc` |
| `claude/hooks/hey-guard.py` | Claude Code PreToolUse hook: HEY reads and drafts run without asking, every send asks. Tests: `claude/hooks/test_hey_guard.py` | Home Manager link on boxai to `~/.claude/hooks/`; registered in boxai's managed policy |
| `zed/settings.json`, `zed/setup` | Zed settings from the Mac, then omazed for the Omarchy theme | `zed/setup` once; Zed and omazed own the file after that |

Shared with the Mac rather than copied: `../herdr/config.toml`, `../herdr/herdr-pick` and `../ghostty/themes` (and `../ghostty/config`, loaded by `ghostty/config` here), linked on boxdesk by Home Manager.

Not here on purpose: the coding agents themselves (Omarchy's mise config declares claude, codex, opencode and others), system packages (a pacman meta-package in the homelab repo), and anything private. This repo is public.
