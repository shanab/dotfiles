# lastpass-cli on boxdesk, for a few weeks only: the owner's move from LastPass to Proton Pass.
# The owner runs `lpass` in their own terminal; no session reads the vault. Remove this file and
# its import when the move is done.
#
# Built from a pinned commit, not 1.6.2 (the AUR's) or nixpkgs' 1.6.1: those can return empty
# fields, without an error, for items in LastPass's newer encryption format.
{ pkgs, ... }:

let
  rev = "4b761f642723db40f73038942f8ca19d3a638924"; # main, 2026-11-25
  lastpass-cli = pkgs.lastpass-cli.overrideAttrs (old: {
    version = "1.6.2-unstable-2026-11-25";
    src = pkgs.fetchFromGitHub {
      owner = "lastpass";
      repo = "lastpass-cli";
      inherit rev;
      hash = "sha256-l9OA2yBqt2+8Rx2MW5uv5JEfB65c5NEGQJTJ2qRxBns=";
    };
    # nixpkgs' CMake-minimum patch is upstream at this commit (it asks for 3.10...4.2).
    # Ours (~/src/ai/proton): `lpass count` (numbers only), `login --once`, and reads stored codes
    # and two settings; it changes nothing lpass writes or uploads.
    patches = [ ../../hosts/boxdesk/lastpass/count-and-codes.patch ];
    # The tarball has no .git, so name the commit in `lpass --version` (LASTPASS-VERSION-GEN).
    postPatch = (old.postPatch or "") + ''
      echo "v1.6.2-${builtins.substring 0 7 rev}" > version
    '';
  });
in
{
  home.packages = [ lastpass-cli ];
}
