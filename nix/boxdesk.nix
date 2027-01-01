{ config, pkgs, ... }:

let
  # This repo (github.com/shanab/dotfiles), checked out at ~/src/dotfiles.
  dotfiles = "${config.home.homeDirectory}/src/dotfiles";
  # Writable link into the checkout: Omarchy's menu and migrations can still edit the
  # file, and every edit shows up in `git diff`.
  link = path: config.lib.file.mkOutOfStoreSymlink "${dotfiles}/${path}";
in
{
  imports = [ ./boxdesk/herdr.nix ./boxdesk/finance.nix ./boxdesk/brain.nix ./boxdesk/agents.nix ./boxdesk/git.nix ./boxdesk/discord.nix ./boxdesk/voice.nix ./boxdesk/bluetooth.nix ./boxdesk/command-center.nix ./boxdesk/brain-web.nix ./boxdesk/tri.nix ./boxdesk/lastpass.nix ./boxdesk/books.nix ./boxdesk/remarkable-send.nix ./boxdesk/boxbox-room.nix ./boxdesk/agent-sessions.nix ./boxdesk/agent-pass.nix ./boxdesk/tailscale.nix ./boxdesk/desk.nix ./boxdesk/ha-update.nix ./boxdesk/boxarr-update.nix ./boxdesk/boxbox-disk.nix ];

  # The user, Nix housekeeping and shared CLI tools: common.nix.

  # Omarchy already ships shared-mime-info (man-db: common.nix); one owner per tool.
  xdg.mime.enable = false;


  # The agent interface.
  home.file.".local/bin/boxdesk".source = link "hosts/boxdesk/bin/boxdesk";
  # Obsidian CLI client (Arch's `obsidian <command>` doesn't reach the running app).
  home.file.".local/bin/obsidian-cli".source = link "linux/bin/obsidian-cli";
  # Claude Code trusts folders under ~/src without asking (the zsh `claude` function runs it).
  home.file.".local/bin/claude-trust".source = link "linux/bin/claude-trust";
  # The second brain (CLI, global Claude files, scheduled jobs): ./boxdesk/brain.nix.

  # Dotfiles: writable links into the repo. Start from what Omarchy seeded at install.
  home.file.".bashrc".source = link "omarchy/bashrc";
  # zsh, started by the bashrc; omarchy-zsh and zsh-autosuggestions come from the meta-package.
  home.file.".zshrc".source = link "omarchy/zshrc";
  home.file.".XCompose".source = link "omarchy/XCompose";
  xdg.configFile = {
    "hypr/hyprland.lua".source = link "omarchy/hypr/hyprland.lua";
    "hypr/autostart.lua".source = link "omarchy/hypr/autostart.lua";
    "hypr/bindings.lua".source = link "omarchy/hypr/bindings.lua";
    "hypr/input.lua".source = link "omarchy/hypr/input.lua";
    "hypr/looknfeel.lua".source = link "omarchy/hypr/looknfeel.lua";
    "hypr/monitors.lua".source = link "omarchy/hypr/monitors.lua";
    "hypr/hyprsunset.conf".source = link "omarchy/hypr/hyprsunset.conf";
    "hypr/xdph.conf".source = link "omarchy/hypr/xdph.conf";
    "omarchy/shell.json".source = link "omarchy/omarchy/shell.json";
    "omarchy/extensions/omarchy-menu.jsonc".source = link "omarchy/omarchy/extensions/omarchy-menu.jsonc";
    "omarchy/hooks/post-update.d/50-boxdesk-status".source = link "omarchy/omarchy/hooks/post-update.d/50-boxdesk-status";
    "omarchy/hooks/post-update.d/40-boxdesk-local-pkgs".source = link "omarchy/omarchy/hooks/post-update.d/40-boxdesk-local-pkgs";
    "omarchy/hooks/pre-refresh-pacman.d/50-boxdesk-hold".source = link "omarchy/omarchy/hooks/pre-refresh-pacman.d/50-boxdesk-hold";
    "foot/foot.ini".source = link "omarchy/foot/foot.ini";
    # The Mac's prompt (omarchy/zshrc sets STARSHIP_CONFIG); Omarchy's stays at ~/.config/starship.toml.
    "starship/starship.toml".source = link "starship/starship.toml";
    "uwsm/env.d/20-nix".source = link "omarchy/uwsm/env.d/20-nix";
    # Agent tools (playwright-cli, chrome-devtools, markitdown, pandoc), from the dotfiles.
    "mise/config.toml".source = link "linux/mise/config.toml";
    # herdr: the Mac's config (keys, picker, look), shared through the dotfiles.
    # Replaces the config Omarchy seeded; Home Manager keeps it as config.toml.hm-backup.
    "herdr/config.toml".source = link "herdr/config.toml";
    "herdr/herdr-pick".source = link "herdr/herdr-pick";
    # Ghostty: the Mac's config and Catppuccin themes, with Linux changes on top.
    "ghostty/config".source = link "linux/ghostty/config";
    "ghostty/themes".source = link "ghostty/themes";
  };
}
