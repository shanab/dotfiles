# boxarr-update on boxdesk: keeps the media stack on boxarr up to date, through boxbox (key in
# ssh-tpm-agent: ./herdr.nix). Weekly, early on Tuesday: back up every service, install the small
# updates one by one, and put the old version back when one doesn't work. A big version is only
# announced: the owner says yes, then a session reads the release notes and runs
# `boxarr-update --run --big`. Monthly, early on the first Wednesday: a snapshot, Ubuntu's updates,
# a restart of boxarr if that is needed, and a check. The scripts and their tests are in the private homelab repo
# (stacks/media/); their docs are docs/media-stack-tools.md there.
{ config, lib, ... }:

let
  homelab = "${config.home.homeDirectory}/src/homelab";
  # boxdesk-notify (~/.local/bin), ssh and python3 (/usr/bin)
  path = lib.concatStringsSep ":" [
    "%h/.local/bin"
    "/usr/local/bin"
    "/usr/bin"
    "/bin"
  ];
  service = description: arguments: {
    Unit = {
      Description = description;
      OnFailure = [ "boxdesk-notify@%n.service" ];
      X-RestartIfChanged = false;
    };
    Service = {
      Type = "oneshot";
      ExecStart = "%h/.local/bin/boxarr-update ${arguments}";
      Environment = [ "PATH=${path}" ];
      TimeoutStartSec = "7h";
      Nice = 10;
      NoNewPrivileges = true;
    };
  };
in
{
  home.file.".local/bin/boxarr-update".source =
    config.lib.file.mkOutOfStoreSymlink "${homelab}/stacks/media/boxarr-update";

  systemd.user.services.boxarr-update =
    service "boxarr-update: weekly backup and small updates of the media stack" "--run";
  systemd.user.timers.boxarr-update = {
    Unit.Description = "boxarr-update: early on Tuesday";
    Timer = {
      # Not Persistent: a missed run waits a week rather than stopping a film in the evening.
      OnCalendar = "Tue 04:30";
      RandomizedDelaySec = "5m";
    };
    Install.WantedBy = [ "timers.target" ];
  };

  systemd.user.services.boxarr-ubuntu =
    service "boxarr-update: monthly Ubuntu updates and restart of boxarr" "--ubuntu";
  systemd.user.timers.boxarr-ubuntu = {
    Unit.Description = "boxarr-update: Ubuntu, early on the first Wednesday of the month";
    Timer = {
      # Not Persistent either: a missed run waits a month rather than restarting boxarr in the evening.
      OnCalendar = "Wed *-*-01..07 04:30";
      RandomizedDelaySec = "5m";
    };
    Install.WantedBy = [ "timers.target" ];
  };
}
