# Hermes Agent on boxdesk, on trial; its runtime is set up by ~/src/ai/hermes (a private repo):
# hermes/setup apply. Hermes writes and rewrites its own hermes-gateway.service, so it isn't
# declared here: only the unit's drop-in folder is ours.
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

  # Herdr's socket alone, for Hermes: the gateway mounts this folder over ~/.config/herdr (in its
  # 20-hidden.conf), so it reaches Herdr without seeing the rest of that folder, such as
  # session-history.json. systemd-socket-proxyd passes each connection on to Herdr's own socket.
  # hermes-gateway Requires this socket and won't start without its folder: tell the hermes session
  # before renaming or removing either.
  systemd.user.sockets.hermes-herdr = {
    Unit.Description = "Herdr's socket for Hermes, without the rest of ~/.config/herdr";
    Socket = {
      ListenStream = "%h/.local/state/hermes-herdr/herdr.sock";
      SocketMode = "0600";
      DirectoryMode = "0700";
    };
    Install.WantedBy = [ "sockets.target" ];
  };
  systemd.user.services.hermes-herdr = {
    Unit = {
      Description = "Passes Hermes' connections on to Herdr's socket";
      Requires = [ "hermes-herdr.socket" ];
      After = [ "hermes-herdr.socket" ];
    };
    Service = {
      ExecStart = "/usr/lib/systemd/systemd-socket-proxyd --exit-idle-time=10min %h/.config/herdr/herdr.sock";
      MemoryMax = "64M";
      NoNewPrivileges = true;
    };
  };
}
