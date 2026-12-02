# boxai's part of boxdesk's disk unlock (homelab docs/boxdesk-unlock-spec.md, section 3.2):
# `boxdesk-unlock` reaches boxdesk's boot prompt with a key allowed only there. The Host
# boxdesk-boot entry is in hosts/boxai/ssh/config.tmpl.
{ config, ... }:

{
  home.file.".local/bin/boxdesk-unlock".source =
    config.lib.file.mkOutOfStoreSymlink "${config.home.homeDirectory}/src/dotfiles/hosts/boxai/bin/boxdesk-unlock";
}
