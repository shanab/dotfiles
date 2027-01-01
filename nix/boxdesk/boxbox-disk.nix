# boxbox-disk on boxdesk: how the disk of boxbox, the server under this machine, has been doing. A watcher there
# tells the Mac mini every 10 seconds; once a day, before the evening, this looks through what it kept and
# puts it on the owner's list only when something was wrong. By hand: `boxbox-disk [DAYS]`. The scripts are in
# the private homelab repo (proxmox/host/); their docs are docs/boxbox-freezes.md there.
{ config, ... }:

let
  homelab = "${config.home.homeDirectory}/src/homelab";
in
{
  home.file.".local/bin/boxbox-disk".source =
    config.lib.file.mkOutOfStoreSymlink "${homelab}/proxmox/host/disk-report";

  systemd.user.services.boxbox-disk = {
    Unit = {
      Description = "boxbox-disk: was anything wrong with the server's disk in the last day?";
      X-RestartIfChanged = false;
    };
    Service = {
      Type = "oneshot";
      ExecStart = "%h/.local/bin/boxbox-disk --tell";
      # 1: something was wrong, and it's on the owner's list
      SuccessExitStatus = 1;
      Environment = [ "PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin" ];
      TimeoutStartSec = "2min";
      NoNewPrivileges = true;
    };
  };
  systemd.user.timers.boxbox-disk = {
    Unit.Description = "boxbox-disk: every day at 17:30";
    Timer.OnCalendar = "*-*-* 17:30";
    Install.WantedBy = [ "timers.target" ];
  };
}
