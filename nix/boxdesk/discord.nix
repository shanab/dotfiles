# The Discord companion (homelab docs/discord-companion-spec.md; code in hosts/boxdesk/discord/;
# moved from boxai, docs/boxdesk-consolidation-spec.md phase 3):
# discord-session (the session's command line), boxdesk-discord-hook (Claude Code hooks to a spool),
# and boxdesk-discord.service. The service stays dormant until the terminal `discord` runs under
# discord-session, so installing it changes nothing for the session that runs today.
{ config, pkgs, ... }:

let
  dotfiles = "${config.home.homeDirectory}/src/dotfiles";
  # Writable link into the checkout, so every edit shows up in `git diff` (as in nix/boxdesk.nix).
  link = path: config.lib.file.mkOutOfStoreSymlink "${dotfiles}/${path}";
  py = pkgs.python3Packages;
  # The companion from the store: discord.py from nixpkgs, and the tests run in the build.
  boxdesk-discord = py.buildPythonApplication {
    pname = "boxdesk-discord";
    version = "0.1.0";
    pyproject = true;
    src = ../../hosts/boxdesk/discord;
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
  home.packages = [ boxdesk-discord ];

  home.file = {
    ".local/bin/discord-session".source = link "hosts/boxdesk/discord/session/discord-session";
    ".local/bin/boxdesk-discord-hook".source = link "hosts/boxdesk/discord/hook/boxdesk-discord-hook";
    ".local/share/boxdesk-discord/claude-settings.json".source =
      link "hosts/boxdesk/discord/session/claude-settings.json";
    ".local/share/boxdesk-discord/discord-instructions.md".source =
      link "hosts/boxdesk/discord/session/discord-instructions.md";
  };

  xdg.configFile."boxdesk-discord/config.toml".source = link "hosts/boxdesk/discord/config.toml";

  systemd.user.services.boxdesk-discord = {
    Unit = {
      Description = "Discord companion for the Claude session in the terminal discord (boxdesk)";
      After = [ "boxdesk-agents.service" ];
    };
    Service = {
      ExecStart = "${boxdesk-discord}/bin/boxdesk-discord run";
      Restart = "on-failure";
      RestartSec = 10;
      # hc, claude (Omarchy's agent-accounts wrapper), jq and discord-session; the agents' PATH
      Environment = [
        "PATH=%h/.local/bin:%h/.local/state/omarchy/agent-accounts/bin:%h/.local/share/mise/shims:%h/.nix-profile/bin:/nix/var/nix/profiles/default/bin:/usr/local/bin:/usr/bin:/bin"
      ];
      NoNewPrivileges = true;
      # No PrivateTmp: its mount namespace hides /proc/<pid>/cwd of the session's processes, so the
      # plugin check can't see the plugin (2026-12-02: three needless restarts of the live session).
      UMask = "0077";
    };
    Install.WantedBy = [ "default.target" ];
  };
}
