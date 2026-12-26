# Hermes Agent on boxdesk, on trial (~/src/ai/hermes, a private repo). Hermes writes and rewrites
# its own hermes-gateway.service, so it isn't declared here: only the unit's drop-in folder is ours.
{ config, ... }:

{
  # Puts Hermes' phone page on the tailnet (Serve, port 8443); the owner runs it once with sudo.
  home.file.".local/bin/hermes-tailscale-serve".source = config.lib.file.mkOutOfStoreSymlink
    "${config.home.homeDirectory}/src/dotfiles/hosts/boxdesk/bin/hermes-tailscale-serve";

  xdg.configFile."systemd/user/hermes-gateway.service.d/10-limits.conf".text = ''
    [Service]
    # At most 2 GB in total: 1.5 GB of memory and 0.5 GB of swap, for Hermes and every program it starts.
    MemoryMax=1536M
    MemorySwapMax=512M
    # Outside app.slice: systemd-oomd watches that slice's memory pressure and may close anything in it, Herdr included.
    Slice=background.slice
    # One killed command doesn't take the service down.
    OOMPolicy=continue
    NoNewPrivileges=yes
    # Hermes' Claude plugin would otherwise run `claude update`; Claude Code is a pacman package here.
    Environment=DISABLE_AUTOUPDATER=1
  '';

  # What Hermes can't see, kept in its private repo.
  xdg.configFile."systemd/user/hermes-gateway.service.d/20-hidden.conf".source =
    config.lib.file.mkOutOfStoreSymlink "${config.home.homeDirectory}/src/ai/hermes/hermes/service/20-hidden.conf";
}
