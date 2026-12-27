# agent-pass: lets agents save secrets in Proton Pass and hand saved ones to programs without seeing
# them, around Proton's pass-cli. The program and its skill live in ~/src/ai/proton (a private repo).
# The owner sets it up in their own terminal (`agent-pass setup`); nothing about the account is here.
{ config, ... }:

let
  src = "${config.home.homeDirectory}/src/ai/proton/tools/agent-pass";
  siteLogin = "${config.home.homeDirectory}/src/ai/proton/tools/site-login";
in
{
  home.file.".local/bin/agent-pass".source = config.lib.file.mkOutOfStoreSymlink "${src}/agent-pass";
  home.file.".claude/skills/agent-pass".source = config.lib.file.mkOutOfStoreSymlink "${src}/skill";

  # Lets agents log in to websites in Chrome through agent-pass (`agent-pass login`): Chrome lets
  # only our own extension, by its fixed ID, start agent-pass. The other hosts in that folder stay.
  home.file.".config/google-chrome/NativeMessagingHosts/site_login.json".source =
    config.lib.file.mkOutOfStoreSymlink "${siteLogin}/site_login.json";
  home.file.".claude/skills/site-login".source = config.lib.file.mkOutOfStoreSymlink "${siteLogin}/skill";
}
