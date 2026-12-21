# Bluetooth on boxdesk: keep the Pixel Buds untrusted, so they connect only when boxdesk asks
# instead of coming back on their own after a disconnect or a switch to another device.
# The why and how are in hosts/boxdesk/bin/boxdesk-bt-untrust.
{ config, ... }:

let
  dotfiles = "${config.home.homeDirectory}/src/dotfiles";
  link = path: config.lib.file.mkOutOfStoreSymlink "${dotfiles}/${path}";
in
{
  home.file.".local/bin/boxdesk-bt-untrust".source = link "hosts/boxdesk/bin/boxdesk-bt-untrust";

  systemd.user.services.boxdesk-bt-untrust = {
    Unit.Description = "Keep the Pixel Buds untrusted on boxdesk (no auto-reconnect)";
    Service = {
      ExecStart = "%h/.local/bin/boxdesk-bt-untrust";
      Environment = "PATH=/usr/bin";
      Restart = "always";
      RestartSec = 5;
    };
    Install.WantedBy = [ "default.target" ];
  };
}
