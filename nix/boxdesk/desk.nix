# Desk on boxdesk: the owner's list and, step by step, the way to talk to the agents, in place of
# Discord (~/src/ai/desk, a private repo; docs/plan.md, phase 1). One Rust program on
# 127.0.0.1:3130; Tailscale Serve puts it on the tailnet (port 8444, run once by the owner with sudo).
# `desk setup apply` in that repo copies the built program to ~/.local/share/desk/bin, so a build
# never touches the running one; until that copy exists the service stays off.
{ config, pkgs, ... }:

let
  whisper = import ./whisper.nix { inherit pkgs; };
in
{
  home.file.".local/bin/desk".source =
    config.lib.file.mkOutOfStoreSymlink "${config.home.homeDirectory}/.local/share/desk/bin/desk";

  systemd.user.services.desk = {
    Unit = {
      Description = "desk: the owner's list on 127.0.0.1:3130";
      ConditionPathExists = "%h/.local/share/desk/bin/desk";
      # The sandbox below binds these; without them it would fail and retry every 5 s for ever.
      ConditionPathIsDirectory = [ "%h/.config/desk" "%h/.local/state/desk" ];
      StartLimitIntervalSec = 0;
    };
    Service = {
      ExecStart = "%h/.local/share/desk/bin/desk serve";
      # On purpose: Desk lets a connection in only when it comes from root, that is from Tailscale
      # Serve, and looks that up in /proc/net/tcp. Inside this sandbox every other user shows there
      # as nobody; opened by systemd outside it and handed over as standard input, the real ones show.
      StandardInput = "file:/proc/net/tcp";
      StandardOutput = "journal";
      StandardError = "journal";
      Restart = "always";
      RestartSec = 5;
      # Outside app.slice, where systemd-oomd may close anything. Desk stays under 100 MB; whisper
      # runs inside it for a few seconds at a time and needs about 1.3 GB.
      Slice = "background.slice";
      MemoryMax = "1536M";
      MemorySwapMax = "512M";
      OOMPolicy = "continue";
      # The sandbox: the home folder is hidden but for Desk's own folders, so whisper and its model
      # come by store path (the links in the home folder don't resolve in here).
      NoNewPrivileges = true;
      ProtectSystem = "strict";
      PrivateTmp = true;
      ProtectHome = "tmpfs";
      LockPersonality = true;
      RestrictSUIDSGID = true;
      CapabilityBoundingSet = "";
      BindPaths = [ "%h/.local/share/desk" "%h/.local/state/desk" ];
      BindReadOnlyPaths = [ "%h/.config/desk" "%h/.local/share/desk/bin" ];
      InaccessiblePaths = [ "-/usr/bin/systemd-run" "-/dev/tpmrm0" "-/dev/tpm0" "-/var/log/journal" "-/run/log/journal" ];
      UnsetEnvironment = [ "SSH_AUTH_SOCK" "DBUS_SESSION_BUS_ADDRESS" "WAYLAND_DISPLAY" "DISPLAY" "HYPRLAND_INSTANCE_SIGNATURE" ];
      Environment = [
        "PATH=/usr/local/bin:/usr/bin:/bin"
        "DESK_WHISPER=${whisper.whisper}/bin/whisper-cli"
        "DESK_WHISPER_MODEL=${whisper.model}"
      ];
    };
    Install.WantedBy = [ "default.target" ];
  };

  # Desk's hands: the only part of Desk that touches Herdr and wakes agents (`agents wake`), so
  # desk.service keeps its sandbox without them. Unix sockets only, no network; it writes only its
  # own state (hands.sock) and the agents' parked list. agents recognises it by this unit's cgroup.
  systemd.user.services.desk-hands = {
    Unit = {
      Description = "desk hands: Herdr and waking agents, for desk.service";
      ConditionPathExists = "%h/.local/share/desk/bin/desk";
      ConditionPathIsDirectory = [ "%h/.config/desk" "%h/.local/state/desk" ];
      StartLimitIntervalSec = 0;
    };
    Service = {
      ExecStart = "%h/.local/share/desk/bin/desk hands";
      Restart = "always";
      RestartSec = 5;
      Slice = "background.slice";
      MemoryMax = "128M";
      MemorySwapMax = "64M";
      NoNewPrivileges = true;
      ProtectSystem = "strict";
      PrivateTmp = true;
      ProtectHome = "tmpfs";
      PrivateNetwork = true;
      RestrictAddressFamilies = "AF_UNIX";
      LockPersonality = true;
      RestrictSUIDSGID = true;
      CapabilityBoundingSet = "";
      BindPaths = [ "%h/.local/state/desk" "%h/.local/state/agents" ];
      # Herdr's folder for its socket and config; agents and the folder it lives in; the
      # conversations `agents wake` looks up.
      BindReadOnlyPaths = [
        "%h/.local/share/desk/bin"
        "%h/.config/desk"
        "%h/.config/herdr"
        "%h/.local/bin/agents"
        "%h/src/dotfiles/hosts/boxdesk/bin"
        "%h/.claude/projects"
      ];
      InaccessiblePaths = [ "-/usr/bin/systemd-run" "-/dev/tpmrm0" "-/dev/tpm0" "-/var/log/journal" "-/run/log/journal" ];
      UnsetEnvironment = [ "SSH_AUTH_SOCK" "DBUS_SESSION_BUS_ADDRESS" "WAYLAND_DISPLAY" "DISPLAY" "HYPRLAND_INSTANCE_SIGNATURE" ];
      Environment = [ "PATH=/usr/local/bin:/usr/bin:/bin" ];
    };
    Install.WantedBy = [ "default.target" ];
  };

  # Desk's look at Diwan's apps every five minutes (`desk apps`): it reads Diwan's registry and the
  # folders of apps without a port, connects to 127.0.0.1 and to desk.sock, and writes nothing.
  # No OnFailure: it ends with 1 while Desk is down, which would be a notice every five minutes;
  # `desk setup` says when the last run failed. An app with a folder in the registry needs that
  # folder in BindReadOnlyPaths too.
  systemd.user.services.desk-apps = {
    Unit = {
      Description = "desk apps: how Diwan's apps are doing, for Desk";
      ConditionPathExists = "%h/.local/share/desk/bin/desk";
    };
    Service = {
      Type = "oneshot";
      ExecStart = "%h/.local/share/desk/bin/desk apps";
      TimeoutStartSec = 120;
      Slice = "background.slice";
      MemoryMax = "100M";
      ProtectHome = "tmpfs";
      ProtectSystem = "strict";
      BindReadOnlyPaths = [
        "%h/.local/share/desk/bin"
        "-%h/.local/state/desk/desk.sock"
        "%h/src/diwan/registry.json"
        "-%h/src/ai/bike/site"
      ];
      InaccessiblePaths = [ "-%t" ];
      PrivateTmp = true;
      PrivateDevices = true;
      NoNewPrivileges = true;
      CapabilityBoundingSet = "";
      RestrictAddressFamilies = [ "AF_UNIX" "AF_INET" ];
      RestrictNamespaces = true;
      RestrictSUIDSGID = true;
      LockPersonality = true;
      MemoryDenyWriteExecute = true;
      SystemCallFilter = "@system-service";
    };
  };
  systemd.user.timers.desk-apps = {
    Unit.Description = "desk apps every five minutes";
    Timer = {
      OnBootSec = "2min";
      OnUnitActiveSec = "5min";
    };
    Install.WantedBy = [ "timers.target" ];
  };
}
