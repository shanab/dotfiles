# finance-tracker on boxai (homelab docs/private-repos-backup-spec.md, section 4.1): the daily
# bank sync, the API and the dashboard, as user units. The app lives in ~/src/finance-tracker
# (a private repo, not this one); these units only run it. Both servers listen on loopback;
# boxdesk reaches the dashboard through `finance` (an SSH tunnel to 127.0.0.1:3000).
{ config, lib, ... }:

let
  repo = "${config.home.homeDirectory}/src/finance-tracker";
  dotfiles = "${config.home.homeDirectory}/src/dotfiles";
  # Switched off 2026-12-16: finance moved to boxdesk (homelab docs/boxdesk-consolidation-spec.md,
  # phase 3). Two syncs a day would spend the banks' request budget twice.
  syncTimer = false;
  dashboard = false;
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
    config.lib.file.mkOutOfStoreSymlink "${dotfiles}/hosts/boxdesk/bin/finance-agent";

  # The daily sync at 09:00 and its retries at 14:00 and 18:00 (homelab spec 4.1). Both
  # are background runs (--background: no PSU headers, at most 3 requests per account,
  # endpoint and day; banks allow 4 per 24 h). Revolut failed at 07:00 (06:00 UTC) on
  # 4-6 Dec 2026 and worked later the same days, and Enable Banking advises retrying
  # ASPSP_ERROR after 1-4 h and a rate limit after 6 h. The retry syncs only accounts
  # whose latest attempt today failed, and exits 0 on bank errors: after 3 failed
  # attempts in a row finance-tracker sends one notice itself, and one on recovery.
  # A shared lock keeps the two from overlapping.
  systemd.user.services.finance-sync = {
    Unit = {
      Description = "finance-tracker: bank sync through Enable Banking";
      # Exit 1 only when no account synced (or a crash).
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
      ExecStart = "/usr/bin/flock -w 900 %t/finance-sync.lock ${repo}/.venv/bin/finance-tracker bank sync --background";
      TimeoutStartSec = 1200;
      NoNewPrivileges = true;
    };
  };

  systemd.user.timers.finance-sync = {
    Unit.Description = "finance-tracker: bank sync every day at 09:00";
    Timer = {
      OnCalendar = "*-*-* 09:00";
      Persistent = true;
    };
  } // lib.optionalAttrs syncTimer { Install.WantedBy = [ "timers.target" ]; };

  systemd.user.services.finance-sync-retry = {
    Unit = {
      Description = "finance-tracker: retry the accounts whose sync failed today";
      # Bank errors exit 0 (finance-tracker notifies streaks); this fires on crashes.
      OnFailure = [ "boxai-notify@%n.service" ];
      X-RestartIfChanged = false;
    };
    Service = {
      Type = "oneshot";
      WorkingDirectory = repo;
      Environment = [ "PATH=${path}" ];
      ExecStart = "/usr/bin/flock -w 900 %t/finance-sync.lock ${repo}/.venv/bin/finance-tracker bank sync --background --retry-failed";
      TimeoutStartSec = 1200;
      NoNewPrivileges = true;
    };
  };

  # Not Persistent: a retry missed while boxai was off is skipped, so a boot can't
  # stack extra requests on top of the day's budget.
  systemd.user.timers.finance-sync-retry = {
    Unit.Description = "finance-tracker: retry failed accounts at 14:00 and 18:00";
    Timer.OnCalendar = "*-*-* 14,18:00";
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
