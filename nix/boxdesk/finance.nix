# finance on boxdesk: opens finance-tracker's dashboard, which runs on boxai's loopback,
# through an SSH tunnel to boxai's 127.0.0.1:3000 (hosts/boxdesk/bin/finance). boxai's
# authorized_keys allows the boxdesk key that one forward only (permitopen). Design: homelab
# docs/private-repos-backup-spec.md, section 4.1.
{ config, ... }:

let
  dotfiles = "${config.home.homeDirectory}/src/dotfiles";
in
{
  home.file.".local/bin/finance".source =
    config.lib.file.mkOutOfStoreSymlink "${dotfiles}/hosts/boxdesk/bin/finance";
}
