# boxdesk's side of herdr on boxai: ssh-tpm-agent serves the key in boxdesk's vTPM that
# `ssh boxai` (and so herdr's saved machine boxai) uses. The agent comes from the
# shanab-boxdesk meta-package (hosts/boxdesk/pacman); this enables its user socket, the
# same as `systemctl --user enable ssh-tpm-agent.socket`. Apply `boxdesk apply pkgs` first.
# Design: homelab docs/boxdesk-herdr-on-boxai-spec.md.
{ config, ... }:

{
  xdg.configFile."systemd/user/sockets.target.wants/ssh-tpm-agent.socket".source =
    config.lib.file.mkOutOfStoreSymlink "/usr/lib/systemd/user/ssh-tpm-agent.socket";
}
