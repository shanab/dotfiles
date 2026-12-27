# Voice messages for the Discord butler (homelab docs/discord-voice-spec.md): whisper.cpp
# with its ggml-small model, and the UserPromptSubmit hook that uses them
# (hosts/boxdesk/discord/hook/boxdesk-discord-voice, registered in the managed Claude policy).
# ffmpeg comes from Omarchy's pacman package (/usr/bin/ffmpeg), which many desktop apps need;
# a second copy from Nix would make `boxdesk status` report two owners.
{ config, pkgs, ... }:

let
  dotfiles = "${config.home.homeDirectory}/src/dotfiles";
  link = path: config.lib.file.mkOutOfStoreSymlink "${dotfiles}/${path}";
  whisper = import ./whisper.nix { inherit pkgs; };
in
{
  home.packages = [
    whisper.whisper # whisper-cli, shared with desk.nix (whisper.nix)
  ];

  home.file = {
    ".local/share/whisper.cpp/ggml-small.bin".source = whisper.model;
    ".local/bin/boxdesk-discord-voice".source = link "hosts/boxdesk/discord/hook/boxdesk-discord-voice";
  };
}
