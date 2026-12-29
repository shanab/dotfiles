# boxarr-update on boxdesk: keeps the media stack on boxarr up to date, through boxbox (key in
# ssh-tpm-agent: ./herdr.nix). Weekly, early on Tuesday: back up every service, install the small
# updates one by one, and put the old version back when one doesn't work. A big version is only
# announced: the owner says yes, then a session reads the release notes and runs
# `boxarr-update --run --big`. The scripts and their tests are in the private homelab repo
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
in
{
  home.file.".local/bin/boxarr-update".source =
    config.lib.file.mkOutOfStoreSymlink "${homelab}/stacks/media/boxarr-update";

  systemd.user.services.boxarr-update = {
    Unit = {
      Description = "boxarr-update: weekly backup and small updates of the media stack";
      OnFailure = [ "boxdesk-notify@%n.service" ];
      X-RestartIfChanged = false;
    };
    Service = {
      Type = "oneshot";
      ExecStart = "%h/.local/bin/boxarr-update --run";
      Environment = [ "PATH=${path}" ];
      TimeoutStartSec = "4h";
      Nice = 10;
      NoNewPrivileges = true;
    };
  };
  systemd.user.timers.boxarr-update = {
    Unit.Description = "boxarr-update: early on Tuesday";
    Timer = {
      # Not Persistent: a missed run waits a week rather than stopping a film in the evening.
      OnCalendar = "Tue 04:30";
      RandomizedDelaySec = "5m";
    };
    Install.WantedBy = [ "timers.target" ];
  };
}
