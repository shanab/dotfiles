# brain-web on boxdesk: the Brain app at /brain (command-center platform spec, section 8).
# The app lives in ~/src/ai/brain-web (a private repo); this unit only runs it.
{ config, lib, ... }:

let
  repo = "${config.home.homeDirectory}/src/ai/brain-web";
  # brain (the vault's CLI) and mise's node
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
  systemd.user.services.brain-web = {
    Unit = {
      Description = "brain-web: the Brain app on 127.0.0.1:3110";
      # Restart whenever it stops, for any reason, and never give up.
      StartLimitIntervalSec = 0;
    };
    Service = {
      WorkingDirectory = repo;
      # CC_SITE_HOST (the tailnet name) for the X-Forwarded-Host check; kept out of this public repo.
      EnvironmentFile = "-%h/.config/command-center/site.env";
      Environment = [
        "PATH=${path}"
        "NODE_ENV=production"
        "NEXT_TELEMETRY_DISABLED=1"
      ];
      ExecStart = "${repo}/node_modules/.bin/next start -p 3110 -H 127.0.0.1";
      Restart = "always";
      RestartSec = 10;
      MemoryMax = "512M";
      NoNewPrivileges = true;
    };
    Install.WantedBy = [ "default.target" ];
  };
}
