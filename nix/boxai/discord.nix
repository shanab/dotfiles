# The Discord companion (homelab docs/discord-companion-spec.md; code in hosts/boxai/discord/):
# discord-session (the session's command line), boxai-discord-hook (Claude Code hooks to a spool),
# and boxai-discord.service. The service stays dormant until the terminal `discord` runs under
# discord-session, so installing it changes nothing for the session that runs today.
{ config, pkgs, ... }:

let
  dotfiles = "${config.home.homeDirectory}/src/dotfiles";
  # Writable link into the checkout, so every edit shows up in `git diff` (as in nix/boxai.nix).
  link = path: config.lib.file.mkOutOfStoreSymlink "${dotfiles}/${path}";
  py = pkgs.python3Packages;
  # The companion from the store: discord.py from nixpkgs, and the tests run in the build.
  boxai-discord = py.buildPythonApplication {
    pname = "boxai-discord";
    version = "0.1.0";
    pyproject = true;
    src = ../../hosts/boxai/discord;
    build-system = [ py.setuptools ];
    # No voice-channel support: it would pull in ffmpeg and libopus (voice messages are attachments)
    dependencies = [ (py.discordpy.override { withVoice = false; }) ];
    nativeCheckInputs = [
      py.pytestCheckHook
      pkgs.bash
      pkgs.jq
    ];
  };
in
{
  home.packages = [ boxai-discord ];

  home.file = {
    ".local/bin/discord-session".source = link "hosts/boxai/discord/session/discord-session";
    ".local/bin/boxai-discord-hook".source = link "hosts/boxai/discord/hook/boxai-discord-hook";
    ".local/share/boxai-discord/claude-settings.json".source =
      link "hosts/boxai/discord/session/claude-settings.json";
    ".local/share/boxai-discord/discord-instructions.md".source =
      link "hosts/boxai/discord/session/discord-instructions.md";
  };

  xdg.configFile."boxai-discord/config.toml".source = link "hosts/boxai/discord/config.toml";

  systemd.user.services.boxai-discord = {
    Unit = {
      Description = "Discord companion for the Claude session in the terminal discord (boxai)";
      After = [ "boxai-agents.service" ];
    };
    Service = {
      ExecStart = "${boxai-discord}/bin/boxai-discord run";
      Restart = "on-failure";
      RestartSec = 10;
      # hc, claude, jq and discord-session; the same PATH the agents get (hosts/boxai/env.sh)
      Environment = [
        "PATH=%h/.local/bin:%h/.local/share/mise/shims:%h/.nix-profile/bin:/nix/var/nix/profiles/default/bin:/usr/local/bin:/usr/bin:/bin"
      ];
      NoNewPrivileges = true;
      # No PrivateTmp: its mount namespace hides /proc/<pid>/cwd of the session's processes, so the
      # plugin check can't see the plugin (2026-12-02: three needless restarts of the live session).
      UMask = "0077";
    };
    Install.WantedBy = [ "default.target" ];
  };
}
