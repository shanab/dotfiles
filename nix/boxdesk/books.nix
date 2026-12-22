# books on boxdesk: the owner's own e-books from a drop folder to the owner's reMarkable. The
# program lives in ~/src/ai/books (a private repo, not this one); these units only run it.
# Design: that repo's README.md and docs/brief.md.
#
# A path unit runs `books run` whenever ~/Books/to-reMarkable changes; a daily timer catches
# files that arrived while boxdesk was off. `books setup`, once, in a terminal, by the owner,
# creates the Adobe activation and pairs rmapi; until then files wait and rmapi is never called.
#
# books-prices checks, nightly, what the learning list's books to buy cost in five stores (Danish
# storefronts), keeps a price history and sends one DM per discount. It reads the Google Books API
# key from ~/.config/books/env (BOOKS_GOOGLE_API_KEY=…, mode 600), a file the owner creates; without
# it Google Play shows "needs API key" and the other stores still work. Store pages are loaded with
# the system Chromium (pacman), headless, once per store per book.
#
# Source: docs/service.nix in that repo.
{ config, lib, pkgs, ... }:

let
  repo = "${config.home.homeDirectory}/src/ai/books";
  # books; rmapi, acsmdownloader and adept_remove from home.packages; boxdesk-notify (python3)
  path = lib.concatStringsSep ":" [
    "%h/.local/bin"
    "%h/.nix-profile/bin"
    "/usr/local/bin"
    "/usr/bin"
    "/bin"
  ];
in
{
  # libgourou: acsmdownloader, adept_activate, adept_remove. rmapi: the reMarkable cloud (ddvk).
  home.packages = [ pkgs.rmapi pkgs.libgourou ];

  # The CLI follows the repo's release build; `cargo build --release` there updates it.
  home.file.".local/bin/books".source =
    config.lib.file.mkOutOfStoreSymlink "${repo}/target/release/books";

  systemd.user.services.books = {
    Unit = {
      Description = "books: send new books in ~/Books/to-reMarkable to the reMarkable";
      # books notifies about each book itself; this fires only on crashes and timeouts.
      OnFailure = [ "boxdesk-notify@%n.service" ];
      # A switch must never cut a run (an upload) short.
      X-RestartIfChanged = false;
    };
    Service = {
      Type = "oneshot";
      ExecStart = "%h/.local/bin/books run";
      Environment = [
        "PATH=${path}"
        # Quoted: systemd splits an unquoted Environment= value on spaces.
        "\"BOOKS_NOTIFY_CMD=%h/.local/bin/boxdesk-notify\""
      ];
      TimeoutStartSec = "30min";
      Nice = 10;
      NoNewPrivileges = true;
    };
  };

  # Every change in the drop folder (a download finishing, a file saved or moved in) starts a
  # run. books takes its own lock and rescans until the folder is quiet, so bursts are fine.
  systemd.user.paths.books = {
    Unit.Description = "books: watch ~/Books/to-reMarkable";
    Path = {
      PathChanged = "%h/Books/to-reMarkable";
      MakeDirectory = true;
    };
    Install.WantedBy = [ "paths.target" ];
  };

  systemd.user.services.books-prices = {
    Unit = {
      Description = "books: prices of the learning list's books in five stores";
      OnFailure = [ "boxdesk-notify@%n.service" ];
      X-RestartIfChanged = false;
    };
    Service = {
      Type = "oneshot";
      ExecStart = "%h/.local/bin/books prices";
      # books, brain (the learning list), chromium (/usr/bin), curl
      Environment = [
        "PATH=${path}"
        "\"BOOKS_NOTIFY_CMD=%h/.local/bin/boxdesk-notify\""
      ];
      # BOOKS_GOOGLE_API_KEY. "-": optional; the service runs without it.
      EnvironmentFile = "-%h/.config/books/env";
      # 5 stores x a handful of books, a few seconds apart
      TimeoutStartSec = "1h";
      Nice = 10;
      NoNewPrivileges = true;
    };
  };

  # Nightly. Persistent: a night missed while boxdesk was off runs at the next boot.
  systemd.user.timers.books-prices = {
    Unit.Description = "books: nightly price check";
    Timer = {
      OnCalendar = "*-*-* 04:15";
      Persistent = true;
      RandomizedDelaySec = "30m";
    };
    Install.WantedBy = [ "timers.target" ];
  };

  # The safety net: files that arrived while boxdesk or the service was down, and uploads to
  # retry. Persistent: a run missed while boxdesk was off happens at the next boot.
  systemd.user.timers.books = {
    Unit.Description = "books: daily run as a safety net";
    Timer = {
      OnCalendar = "*-*-* 08:00";
      Persistent = true;
      RandomizedDelaySec = "10m";
    };
    Install.WantedBy = [ "timers.target" ];
  };
}
