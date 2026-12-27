# agent-pass: lets agents save secrets in Proton Pass and hand saved ones to programs without seeing
# them, around Proton's pass-cli. The program and its skill live in ~/src/ai/proton (a private repo).
# The owner sets it up in their own terminal (`agent-pass setup`); nothing about the account is here.
{ config, ... }:

let
  src = "${config.home.homeDirectory}/src/ai/proton/tools/agent-pass";
in
{
  home.file.".local/bin/agent-pass".source = config.lib.file.mkOutOfStoreSymlink "${src}/agent-pass";
  home.file.".claude/skills/agent-pass".source = config.lib.file.mkOutOfStoreSymlink "${src}/skill";
}
