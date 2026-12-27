# Tailscale's own tray icon (`tailscale systray`) in the bar's tray, pinned there in
# omarchy/omarchy/shell.json. It shows the connection state, the devices and the exit nodes;
# changing them from its menu needs the owner set as Tailscale's operator (once, with sudo).
{ ... }:

{
  systemd.user.services.tailscale-systray = {
    Unit = {
      Description = "Tailscale's tray icon";
      PartOf = [ "graphical-session.target" ];
      After = [ "graphical-session.target" ];
    };
    Service = {
      ExecStart = "/usr/bin/tailscale systray";
      Restart = "on-failure";
      RestartSec = 5;
      MemoryMax = "128M";
    };
    Install.WantedBy = [ "graphical-session.target" ];
  };
}
