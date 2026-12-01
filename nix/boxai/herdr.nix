# herdr on boxai: the server boxdesk's herdr opens as the saved SSH machine "boxai".
# herdr comes from mise (hosts/boxai/mise.toml); its Claude status hooks from
# linux/claude/setup (`boxai apply claude`). Design: homelab docs/boxdesk-herdr-on-boxai-spec.md.
{ config, ... }:

let
  dotfiles = "${config.home.homeDirectory}/src/dotfiles";
  link = path: config.lib.file.mkOutOfStoreSymlink "${dotfiles}/${path}";
in
{
  home.file.".local/bin/boxai-herdr-server".source = link "hosts/boxai/bin/boxai-herdr-server";

  # The config shared with the Mac and boxdesk, and the picker it binds to prefix+f:
  # commands a server's config declares run on that server.
  xdg.configFile = {
    "herdr/config.toml".source = link "herdr/config.toml";
    "herdr/herdr-pick".source = link "herdr/herdr-pick";
  };

  systemd.user.services.herdr-server = {
    Unit = {
      Description = "herdr server, session default (boxdesk's herdr connects over SSH)";
      # A switch must never restart it: that ends every pane.
      X-RestartIfChanged = false;
    };
    Service = {
      ExecStart = "%h/.local/bin/boxai-herdr-server";
      Restart = "on-failure";
      RestartSec = 5;
    };
    Install.WantedBy = [ "default.target" ];
  };
}
