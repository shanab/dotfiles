# Shared by every Home Manager machine (boxdesk, boxai): the user, Nix housekeeping, and
# CLI tools that no other owner (Omarchy, mise, apt) provides on either machine.
# One owner per tool: `boxdesk status` and `boxai status` list tools found twice on PATH.
{ pkgs, ... }:

{
  home.username = "shanab";
  home.homeDirectory = "/home/shanab";
  home.stateVersion = "26.05";

  programs.home-manager.enable = true;

  # Non-NixOS hosts. No GUI apps come from Nix, so the host GPU setup isn't needed.
  targets.genericLinux.enable = true;
  targets.genericLinux.gpu.enable = false;

  # The distribution ships man-db; one owner per tool.
  programs.man.enable = false;

  home.packages = with pkgs; [
    nvd # readable diffs for `plan home`
    tree
    ncdu
    direnv
    delta # git diffs
    yq-go
    xh # HTTP client
    shellcheck
    shfmt
    nixfmt
    opentofu # `tofu fmt` and `validate` for the homelab's OpenTofu
  ];

  # Weekly cleanup: Home Manager generations older than 30 days, then the store.
  systemd.user.services.nix-cleanup = {
    Unit.Description = "Expire old Home Manager generations and collect Nix garbage";
    Service = {
      Type = "oneshot";
      ExecStart = [
        "${pkgs.home-manager}/bin/home-manager expire-generations '-30 days'"
        "/nix/var/nix/profiles/default/bin/nix-collect-garbage"
      ];
    };
  };
  systemd.user.timers.nix-cleanup = {
    Unit.Description = "Weekly Nix cleanup";
    Timer = {
      OnCalendar = "weekly";
      Persistent = true;
    };
    Install.WantedBy = [ "timers.target" ];
  };
}
