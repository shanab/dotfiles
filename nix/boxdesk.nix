{ config, pkgs, ... }:

let
  # This repo (github.com/shanab/dotfiles), checked out at ~/src/dotfiles.
  dotfiles = "${config.home.homeDirectory}/src/dotfiles";
  # Writable link into the checkout: Omarchy's menu and migrations can still edit the
  # file, and every edit shows up in `git diff`.
  link = path: config.lib.file.mkOutOfStoreSymlink "${dotfiles}/${path}";
in
{
  home.username = "shanab";
  home.homeDirectory = "/home/shanab";
  home.stateVersion = "26.05";

  programs.home-manager.enable = true;

  # Non-NixOS host. No GUI apps come from Nix, so the host GPU setup isn't needed.
  targets.genericLinux.enable = true;
  targets.genericLinux.gpu.enable = false;

  # Omarchy already ships man-db and shared-mime-info; one owner per tool.
  programs.man.enable = false;
  xdg.mime.enable = false;

  # CLI tools that Omarchy and mise don't already provide.
  home.packages = with pkgs; [
    nvd # readable diffs for `boxdesk plan home`
  ];

  # The agent interface.
  home.file.".local/bin/boxdesk".source = link "hosts/boxdesk/bin/boxdesk";
  # Obsidian CLI client (Arch's `obsidian <command>` doesn't reach the running app).
  home.file.".local/bin/obsidian-cli".source = link "linux/bin/obsidian-cli";

  # Dotfiles: writable links into the repo. Start from what Omarchy seeded at install.
  home.file.".bashrc".source = link "omarchy/bashrc";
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
    "foot/foot.ini".source = link "omarchy/foot/foot.ini";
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

  # Weekly cleanup: Home Manager generations older than 30 days, then the store.
  systemd.user.services.nix-cleanup = {
    Unit.Description = "Expire old Home Manager generations and collect Nix garbage";
    Service = {
      Type = "oneshot";
      ExecStart = [
        "${pkgs.home-manager}/bin/home-manager expire-generations '-30 days'"
        "/nix/var/nix/profiles/default/bin/nix-collect-garbage"
      ];
    };
  };
  systemd.user.timers.nix-cleanup = {
    Unit.Description = "Weekly Nix cleanup";
    Timer = {
      OnCalendar = "weekly";
      Persistent = true;
    };
    Install.WantedBy = [ "timers.target" ];
  };
}
