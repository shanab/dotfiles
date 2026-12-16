# Voice messages for the Discord butler (homelab docs/discord-voice-spec.md): whisper.cpp
# with its ggml-small model, and the UserPromptSubmit hook that uses them
# (hosts/boxdesk/discord/hook/boxdesk-discord-voice, registered in the managed Claude policy).
# ffmpeg comes from Omarchy's pacman package (/usr/bin/ffmpeg), which many desktop apps need;
# a second copy from Nix would make `boxdesk status` report two owners.
{ config, pkgs, ... }:

let
  dotfiles = "${config.home.homeDirectory}/src/dotfiles";
  link = path: config.lib.file.mkOutOfStoreSymlink "${dotfiles}/${path}";
  # Multilingual, 488 MB: 6 s for a 21-second message on boxai (spec, section 9); boxdesk has more cores.
  # Pinned to the Hugging Face commit whose file has this SHA-256.
  ggml-small = pkgs.fetchurl {
    name = "ggml-small.bin";
    url = "https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-small.bin";
    sha256 = "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b";
  };
in
{
  home.packages = [
    # whisper-cli. SDL only serves the microphone examples (stream, command, talk-llama).
    (pkgs.whisper-cpp.override { withSDL = false; })
  ];

  home.file = {
    ".local/share/whisper.cpp/ggml-small.bin".source = ggml-small;
    ".local/bin/boxdesk-discord-voice".source = link "hosts/boxdesk/discord/hook/boxdesk-discord-voice";
  };
}
