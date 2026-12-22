# remarkable-send on boxdesk: any DRM-free PDF or EPUB dropped into ~/reMarkable goes to /Inbox on
# the owner's reMarkable. The program lives in ~/src/ai/remarkable-send (a private repo, not this
# one); these units only run it. Bought books go into ~/reMarkable/Books, see books.nix, which also
# installs rmapi. Pairing: `books setup`.
{ config, ... }:

{
  # Follows the repo's release build; `cargo build --release` there updates it.
  home.file.".local/bin/remarkable-send".source =
    config.lib.file.mkOutOfStoreSymlink "${config.home.homeDirectory}/src/ai/remarkable-send/target/release/remarkable-send";

  systemd.user.services.remarkable-send = {
    Unit = {
      Description = "remarkable-send: send new files in ~/reMarkable to the reMarkable";
      # It reports each file itself; this fires only on crashes and timeouts.
      OnFailure = [ "boxdesk-notify@%n.service" ];
      # A switch must never cut an upload short.
      X-RestartIfChanged = false;
    };
    Service = {
      Type = "oneshot";
      ExecStart = "%h/.local/bin/remarkable-send";
      Environment = [
        "PATH=%h/.local/bin:%h/.nix-profile/bin:/usr/local/bin:/usr/bin:/bin"
        "\"REMARKABLE_SEND_NOTIFY_CMD=%h/.local/bin/boxdesk-notify\""
      ];
      TimeoutStartSec = "30min";
      Nice = 10;
      NoNewPrivileges = true;
    };
  };

  systemd.user.paths.remarkable-send = {
    Unit.Description = "remarkable-send: watch ~/reMarkable";
    Path = {
      PathChanged = "%h/reMarkable";
      MakeDirectory = true;
    };
    Install.WantedBy = [ "paths.target" ];
  };

  # Retries failed uploads and catches files that arrived while the service was down.
  systemd.user.timers.remarkable-send = {
    Unit.Description = "remarkable-send: hourly retry";
    Timer = {
      OnCalendar = "hourly";
      Persistent = true;
      RandomizedDelaySec = "5m";
    };
    Install.WantedBy = [ "timers.target" ];
  };
}
