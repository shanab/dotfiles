# boxai's encrypted off-site backup and its failure notices (homelab
# docs/private-repos-backup-spec.md, sections 4.3 and 6). boxai-backup runs restic to the
# Hetzner Storage Box at 07:30, after the bank sync. boxai-notify DMs Ahmed when a unit that
# names `OnFailure = [ "boxai-notify@%n.service" ]` fails, and delivers finance-tracker's
# notices. Retention and checks are in hosts/boxai/bin/boxai-backup.
{ config, lib, pkgs, ... }:

let
  dotfiles = "${config.home.homeDirectory}/src/dotfiles";
  link = path: config.lib.file.mkOutOfStoreSymlink "${dotfiles}/${path}";
  # Turned on once the Storage Box, the repository and a first backup exist (spec phase D).
  timer = false;
in
{
  home.packages = [ pkgs.restic ];

  home.file = {
    ".local/bin/boxai-backup".source = link "hosts/boxai/bin/boxai-backup";
    ".local/bin/boxai-notify".source = link "hosts/boxai/bin/boxai-notify";
  };

  # %i is the failed unit's name (from OnFailure=boxai-notify@%n.service).
  systemd.user.services."boxai-notify@" = {
    Unit.Description = "boxai: DM Ahmed that %i failed";
    Service = {
      Type = "oneshot";
      ExecStart = "%h/.local/bin/boxai-notify --unit %i";
      TimeoutStartSec = 90;
      NoNewPrivileges = true;
    };
  };

  systemd.user.services.boxai-backup = {
    Unit = {
      Description = "boxai: encrypted off-site backup (restic to the Storage Box)";
      OnFailure = [ "boxai-notify@%n.service" ];
      # A switch must never cut a backup short.
      X-RestartIfChanged = false;
    };
    Service = {
      Type = "oneshot";
      ExecStart = "%h/.local/bin/boxai-backup";
      Environment = [
        "PATH=${lib.makeBinPath [ pkgs.restic pkgs.sqlite pkgs.jq ]}:/usr/bin:/bin"
      ];
      TimeoutStartSec = "6h";
      Nice = 10;
      IOSchedulingClass = "idle";
      NoNewPrivileges = true;
    };
  };

  systemd.user.timers.boxai-backup = {
    Unit.Description = "boxai: backup every day at 07:30, after the bank sync";
    Timer = {
      OnCalendar = "*-*-* 07:30";
      Persistent = true;
    };
  } // lib.optionalAttrs timer { Install.WantedBy = [ "timers.target" ]; };
}
