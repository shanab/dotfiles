# ha-update on boxdesk: keeps Home Assistant up to date over `ssh ha` (key in ssh-tpm-agent:
# ./herdr.nix). Weekly, early on Monday: back up, copy the backup here, install the small updates,
# check that everything came back. A big version is only announced: the owner says yes, then a
# session reads the release notes and runs `ha-update --run --big`. In the daytime, a second timer
# passes on alerts from Home Assistant's makers. The script and its tests are in the private homelab
# repo (homeassistant/ha-update); its docs are docs/home-assistant-setup.md there.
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
  service = description: arguments: timeout: {
    Unit = {
      Description = description;
      OnFailure = [ "boxdesk-notify@%n.service" ];
      X-RestartIfChanged = false;
    };
    Service = {
      Type = "oneshot";
      ExecStart = "%h/.local/bin/ha-update ${arguments}";
      Environment = [ "PATH=${path}" ];
      TimeoutStartSec = timeout;
      Nice = 10;
      NoNewPrivileges = true;
    };
  };
in
{
  home.file.".local/bin/ha-update".source =
    config.lib.file.mkOutOfStoreSymlink "${homelab}/homeassistant/ha-update";

  systemd.user.services.ha-update =
    service "ha-update: weekly backup and small updates of Home Assistant" "--run" "8h";
  systemd.user.timers.ha-update = {
    Unit.Description = "ha-update: early on Monday";
    Timer = {
      # The script itself may wait for a quiet moment. Not Persistent: a missed run waits for
      # the next Monday rather than restarting Home Assistant in the middle of the day.
      OnCalendar = "Mon 04:30";
      RandomizedDelaySec = "5m";
    };
    Install.WantedBy = [ "timers.target" ];
  };

  systemd.user.services.ha-update-alerts =
    service "ha-update: alerts from Home Assistant's makers" "--alerts" "10min";
  systemd.user.timers.ha-update-alerts = {
    Unit.Description = "ha-update: look for alerts every three hours in the daytime";
    Timer = {
      OnCalendar = "*-*-* 08,11,14,17,20:20";
      RandomizedDelaySec = "5m";
    };
    Install.WantedBy = [ "timers.target" ];
  };
}
