#!/usr/bin/env bash
# Builds the Ghostty packages in an archlinux:base-devel container, as root (makepkg itself runs as
# a build user). Includes check(): every RTL unit test present, then the whole upstream test suite.
# Leaves *.pkg.tar.zst and SHA256SUMS in the package folder. Needs about 8 GB of memory: run it in
# GitHub Actions or a big machine, never on boxdesk (local-check.sh wraps it for a container).
set -euo pipefail
pkg=$(cd "$(dirname "$0")/.." && pwd)
pacman -Syu --noconfirm --needed git >/dev/null
id builder >/dev/null 2>&1 || useradd -m builder
echo 'builder ALL=(ALL) NOPASSWD: ALL' >/etc/sudoers.d/builder
chown -R builder "$pkg"
cd "$pkg"
rm -f ./*.pkg.tar.zst SHA256SUMS
su builder -c 'makepkg -s --noconfirm --cleanbuild'
sha256sum ./*.pkg.tar.zst | sed 's# \./# #' | tee SHA256SUMS
