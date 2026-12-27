# whisper.cpp and its ggml-small model, shared by voice.nix (the Discord voice hook) and desk.nix
# (Desk's voice notes), so both use the same build and the same file. A plain function, not a module.
{ pkgs }:

{
  # whisper-cli. SDL only serves the microphone examples (stream, command, talk-llama).
  whisper = pkgs.whisper-cpp.override { withSDL = false; };
  # Multilingual, 488 MB: 6 s for a 21-second message on boxai (homelab docs/discord-voice-spec.md,
  # section 9); boxdesk has more cores. Pinned to the Hugging Face commit whose file has this SHA-256.
  model = pkgs.fetchurl {
    name = "ggml-small.bin";
    url = "https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-small.bin";
    sha256 = "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b";
  };
}
