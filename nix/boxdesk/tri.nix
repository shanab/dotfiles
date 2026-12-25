# Tri on boxdesk: the owner's training coach at /tri (command-center platform spec, section 8).
# The app lives in ~/src/ai/garmin/apps/coach (a private repo); these units only run it.
{ config, lib, ... }:

let
  app = "${config.home.homeDirectory}/src/ai/garmin/apps/coach";
  # mise's node
  path = lib.concatStringsSep ":" [
    "%h/.local/share/mise/shims"
    "%h/.nix-profile/bin"
    "/usr/local/bin"
    "/usr/bin"
    "/bin"
  ];
in
{
  systemd.user.services = {
    tri-api = {
      Unit.Description = "tri-api: the training coach's back end on 127.0.0.1:3121";
      Service = {
        # Data in ~/.local/share/garmin-coach and the key in ~/.config/garmin (its defaults), outside this repo.
        WorkingDirectory = "${app}/api";
        ExecStart = "${app}/api/target/release/garmin-coach serve";
        Restart = "on-failure";
        RestartSec = 10;
        MemoryMax = "256M";
        NoNewPrivileges = true;
        UMask = "0077";
      };
      Install.WantedBy = [ "default.target" ];
    };
    tri-web = {
      Unit = {
        Description = "tri-web: the Tri app on 127.0.0.1:3120";
        After = [ "tri-api.service" ];
        Wants = [ "tri-api.service" ];
      };
      Service = {
        WorkingDirectory = "${app}/web";
        # CC_SITE_HOST (the tailnet name) for the X-Forwarded-Host check; kept out of this public repo.
        EnvironmentFile = "-%h/.config/command-center/site.env";
        Environment = [
          "PATH=${path}"
          "NODE_ENV=production"
          "NEXT_TELEMETRY_DISABLED=1"
        ];
        ExecStart = "${app}/web/node_modules/.bin/next start -p 3120 -H 127.0.0.1";
        Restart = "on-failure";
        RestartSec = 10;
        MemoryMax = "512M";
        NoNewPrivileges = true;
      };
      Install.WantedBy = [ "default.target" ];
    };
  };
}
