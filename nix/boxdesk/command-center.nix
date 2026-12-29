# The command center on boxdesk: the gateway (Caddy) and the home page, as user units. The app
# lives in ~/src/diwan (a private repo, not this one); these units only run it.
# Everything listens on loopback. Its address is the name diwan in Tailscale, which passes on to the
# gateway (hosts/boxdesk/names). The old address, boxdesk's own name (cc-tailscale-serve), only sends
# pages on to the new one until nobody uses it. The gateway lets only the owner's tailnet login
# through, read with both names from ~/.config/command-center/gateway.env on the machine.
{ config, lib, pkgs, ... }:

let
  repo = "${config.home.homeDirectory}/src/diwan";
  dotfiles = "${config.home.homeDirectory}/src/dotfiles";
  # mise's node for next
  path = lib.concatStringsSep ":" [
    "%h/.local/bin"
    "%h/.local/share/mise/shims"
    "%h/.nix-profile/bin"
    "/usr/local/bin"
    "/usr/bin"
    "/bin"
  ];
in
{
  home.packages = [ pkgs.caddy ];

  # cc-check <app>: the platform's conformance check.
  home.file.".local/bin/cc-check".source =
    config.lib.file.mkOutOfStoreSymlink "${repo}/bin/cc-check";
  # Serves the site's old address, boxdesk's own name. Needs sudo: the owner runs it.
  home.file.".local/bin/cc-tailscale-serve".source =
    config.lib.file.mkOutOfStoreSymlink "${dotfiles}/hosts/boxdesk/bin/cc-tailscale-serve";

  # The gateway: checks the owner's identity and routes each app's path (config generated from
  # the repo's registry.json by tools/gen-gateway.mjs).
  systemd.user.services.cc-gateway = {
    Unit.Description = "command center: gateway (Caddy) on 127.0.0.1:3080";
    Service = {
      # Without it the gateway would refuse every request; fail loudly instead.
      EnvironmentFile = "%h/.config/command-center/gateway.env";
      ExecStart = "${pkgs.caddy}/bin/caddy run --config ${repo}/gateway/Caddyfile --adapter caddyfile";
      Restart = "on-failure";
      RestartSec = 5;
      MemoryMax = "256M";
      NoNewPrivileges = true;
    };
    Install.WantedBy = [ "default.target" ];
  };

  # The home page (Next.js), built in apps/home.
  systemd.user.services.command-center = {
    Unit.Description = "command center: home page on 127.0.0.1:3100";
    Service = {
      WorkingDirectory = "${repo}/apps/home";
      Environment = [
        "PATH=${path}"
        "NODE_ENV=production"
        "NEXT_TELEMETRY_DISABLED=1"
      ];
      ExecStart = "${repo}/apps/home/node_modules/.bin/next start -p 3100 -H 127.0.0.1";
      Restart = "on-failure";
      RestartSec = 10;
      MemoryMax = "512M";
      NoNewPrivileges = true;
    };
    Install.WantedBy = [ "default.target" ];
  };
}
