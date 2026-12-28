# ssh-tpm-agent serves the SSH keys in boxdesk's vTPM (`ssh boxbox`, `ssh macmini`, `ssh ha`, and
# OpenTofu's SSH to boxbox). It began as herdr's link to boxai, retired 2026-12-19. The agent comes from the
# shanab-boxdesk meta-package (hosts/boxdesk/pacman); this enables its user socket, the
# same as `systemctl --user enable ssh-tpm-agent.socket`. Apply `boxdesk apply pkgs` first.
# Design: homelab docs/boxdesk-herdr-on-boxai-spec.md.
{ config, ... }:

{
  xdg.configFile."systemd/user/sockets.target.wants/ssh-tpm-agent.socket".source =
    config.lib.file.mkOutOfStoreSymlink "/usr/lib/systemd/user/ssh-tpm-agent.socket";
}
