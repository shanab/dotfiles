#!/usr/bin/env bash
# The Arabic render test on built packages, in an archlinux:base-devel container, as root:
#   1. stock Ghostty from Arch must FAIL it (proof the test can see broken Arabic);
#   2. the packages in the package folder (from build.sh) must PASS it.
# Screenshots and reports go to <out-dir>/{stock,rtl}.
#   test.sh <out-dir>
set -euo pipefail
pkg=$(cd "$(dirname "$0")/.." && pwd)
out=${1:?usage: test.sh <out-dir>}
pacman -Syu --noconfirm --needed xorg-server-xvfb xorg-xdpyinfo imagemagick python mesa \
  ttf-jetbrains-mono ttf-cascadia-code >/dev/null

echo "== stock Ghostty (must fail)"
pacman -S --noconfirm ghostty >/dev/null
pacman -Q ghostty
bash "$pkg/tests/render-test.sh" "$out/stock" --expect-fail

echo "== this build (must pass)"
pacman -U --noconfirm "$pkg"/*.pkg.tar.zst >/dev/null
pacman -Q ghostty
ghostty --version | head -3
bash "$pkg/tests/render-test.sh" "$out/rtl"
