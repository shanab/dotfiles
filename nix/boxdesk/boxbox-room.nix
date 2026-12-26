# boxbox-room on boxdesk: how much memory, processor and disk boxbox (the Proxmox host) and boxdesk
# have left. `boxbox-room` prints it; an hourly timer runs `boxbox-room --watch`, which sends one
# DM through boxdesk-notify when something is short and nothing again until it has recovered.
# Read-only over `ssh boxbox` (key in ssh-tpm-agent: ./herdr.nix). State for the "only once" rule:
# ~/.local/state/boxbox-room/. Script and thresholds: hosts/boxdesk/bin/boxbox-room.
{ config, lib, ... }:

let
  dotfiles = "${config.home.homeDirectory}/src/dotfiles";
  # boxdesk-notify (~/.local/bin), ssh and python3 (/usr/bin)
  path = lib.concatStringsSep ":" [
    "%h/.local/bin"
    "/usr/local/bin"
    "/usr/bin"
    "/bin"
  ];
in
{
  home.file.".local/bin/boxbox-room".source =
    config.lib.file.mkOutOfStoreSymlink "${dotfiles}/hosts/boxdesk/bin/boxbox-room";

  systemd.user.services.boxbox-room = {
    Unit = {
      Description = "boxbox-room: tell the owner when boxbox or boxdesk runs short";
      # Shortages are notices from the script; this fires on crashes and failed notices.
      OnFailure = [ "boxdesk-notify@%n.service" ];
      X-RestartIfChanged = false;
    };
    Service = {
      Type = "oneshot";
      ExecStart = "%h/.local/bin/boxbox-room --watch";
      Environment = [ "PATH=${path}" ];
      TimeoutStartSec = "5min";
      Nice = 10;
      NoNewPrivileges = true;
    };
  };

  systemd.user.timers.boxbox-room = {
    Unit.Description = "boxbox-room: hourly look at what boxbox and boxdesk have left";
    Timer = {
      OnCalendar = "hourly";
      Persistent = true;
      RandomizedDelaySec = "5m";
    };
    Install.WantedBy = [ "timers.target" ];
  };
}
