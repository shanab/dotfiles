# finance-tracker on boxai (homelab docs/private-repos-backup-spec.md, section 4.1): the daily
# bank sync, the API and the dashboard, as user units. The app lives in ~/src/finance-tracker
# (a private repo, not this one); these units only run it. Both servers listen on loopback;
# boxdesk reaches the dashboard through `finance` (an SSH tunnel to 127.0.0.1:3000).
{ config, lib, ... }:

let
  repo = "${config.home.homeDirectory}/src/finance-tracker";
  dotfiles = "${config.home.homeDirectory}/src/dotfiles";
  # Turned on when the move from the work laptop is done (spec 4.4, steps 4 and 5).
  syncTimer = true;
  dashboard = true;
  # boxai-notify for the app's notices; mise's node for next
  path = lib.concatStringsSep ":" [
    "%h/.local/bin"
    "%h/.local/share/mise/shims"
    "%h/.nix-profile/bin"
    "/usr/local/bin"
    "/usr/bin"
    "/bin"
  ];
  server = description: extra: {
    Unit = {
      Description = description;
    } // (extra.Unit or { });
    Service = {
      WorkingDirectory = repo;
      Environment = [ "PATH=${path}" ];
      Restart = "on-failure";
      RestartSec = 10;
      MemoryMax = "512M";
      NoNewPrivileges = true;
    } // extra.Service;
  } // lib.optionalAttrs dashboard { Install.WantedBy = [ "default.target" ]; };
in
{
  # The finance agent: Claude Code in the repo, with the repo's CLAUDE.md and .claude/ (spec 4.5).
  home.file.".local/bin/finance-agent".source =
    config.lib.file.mkOutOfStoreSymlink "${dotfiles}/hosts/boxai/bin/finance-agent";

  systemd.user.services.finance-sync = {
    Unit = {
      Description = "finance-tracker: bank sync through Enable Banking";
      OnFailure = [ "boxai-notify@%n.service" ];
      # A switch must never cut a sync short.
      X-RestartIfChanged = false;
    };
    Service = {
      Type = "oneshot";
      WorkingDirectory = repo;
      Environment = [ "PATH=${path}" ];
      # After a boot, Persistent= runs a missed sync at once: give the network a minute first.
      ExecStartPre = "/usr/bin/timeout 60 /bin/sh -c 'until getent hosts api.enablebanking.com >/dev/null; do sleep 2; done'";
      ExecStart = "${repo}/.venv/bin/finance-tracker bank sync";
      TimeoutStartSec = 600;
      NoNewPrivileges = true;
    };
  };

  systemd.user.timers.finance-sync = {
    Unit.Description = "finance-tracker: bank sync every day at 07:00";
    Timer = {
      OnCalendar = "*-*-* 07:00";
      Persistent = true;
    };
  } // lib.optionalAttrs syncTimer { Install.WantedBy = [ "timers.target" ]; };

  systemd.user.services.finance-api = server "finance-tracker: API on 127.0.0.1:8787" {
    Service.ExecStart = "${repo}/.venv/bin/uvicorn finance_tracker.api.main:create_app --factory --host 127.0.0.1 --port 8787";
  };

  systemd.user.services.finance-web = server "finance-tracker: dashboard on 127.0.0.1:3000" {
    Unit = {
      Wants = [ "finance-api.service" ];
      After = [ "finance-api.service" ];
    };
    Service = {
      WorkingDirectory = "${repo}/apps/web";
      Environment = [
        "PATH=${path}"
        "NODE_ENV=production"
        "NEXT_TELEMETRY_DISABLED=1"
      ];
      ExecStart = "${repo}/apps/web/node_modules/.bin/next start -p 3000 -H 127.0.0.1";
    };
  };
}
