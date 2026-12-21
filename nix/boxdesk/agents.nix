# boxdesk as the always-on home of the agents (homelab docs/boxdesk-consolidation-spec.md):
# herdr-core and the long-running Claude terminals, started at boot. herdr-core and Tailscale
# come from the meta-package (hosts/boxdesk/pacman); linger and tailscaled are switched on by
# `boxdesk apply pkgs`. The Claude policy is a managed settings file (`boxdesk apply private`).
{ config, ... }:

let
  dotfiles = "${config.home.homeDirectory}/src/dotfiles";
  link = path: config.lib.file.mkOutOfStoreSymlink "${dotfiles}/${path}";
in
{
  home.file = {
    ".local/bin/boxdesk-agents-start".source = link "hosts/boxdesk/bin/boxdesk-agents-start";
    # Claude Code: HEY reads and drafts run, sends ask (registered in the managed policy)
    ".claude/hooks/hey-guard.py".source = link "linux/claude/hooks/hey-guard.py";
    # One Discord DM to Ahmed (finance and brain notices, failed units), from the Discord bot.
    ".local/bin/boxdesk-notify".source = link "hosts/boxdesk/bin/boxdesk-notify";
    # The Herdr "discord" workspace: the viewer that follows the Discord session across
    # restarts, and the check that keeps one such workspace open.
    ".local/bin/boxdesk-discord-view".source = link "hosts/boxdesk/bin/boxdesk-discord-view";
    ".local/bin/boxdesk-discord-workspace".source = link "hosts/boxdesk/bin/boxdesk-discord-workspace";
  };

  # Keeps one Herdr workspace on the Discord session while Herdr runs; never starts Herdr.
  systemd.user.services.boxdesk-discord-workspace = {
    Unit.Description = "Herdr workspace on the Discord Claude session (boxdesk)";
    Service = {
      ExecStart = "%h/.local/bin/boxdesk-discord-workspace --watch";
      Environment = "PATH=%h/.local/bin:/usr/bin";
      Restart = "always";
      RestartSec = 10;
    };
    Install.WantedBy = [ "default.target" ];
  };

  # %i is the failed unit's name (from OnFailure=boxdesk-notify@%n.service).
  systemd.user.services."boxdesk-notify@" = {
    Unit.Description = "boxdesk: DM Ahmed that %i failed";
    Service = {
      Type = "oneshot";
      ExecStart = "%h/.local/bin/boxdesk-notify --unit %i";
      TimeoutStartSec = 90;
      NoNewPrivileges = true;
    };
  };

  # herdr-core and Claude Remote Control (`rc`); the Discord butler joins in phase 3.
  systemd.user.services.boxdesk-agents = {
    Unit = {
      Description = "herdr-core and the long-running Claude terminals (boxdesk)";
      # A switch must never restart the agents: that would drop phone sessions.
      X-RestartIfChanged = false;
    };
    Service = {
      Type = "oneshot";
      RemainAfterExit = true;
      ExecStart = "%h/.local/bin/boxdesk-agents-start";
      TimeoutStartSec = 300;
    };
    Install.WantedBy = [ "default.target" ];
  };
}
