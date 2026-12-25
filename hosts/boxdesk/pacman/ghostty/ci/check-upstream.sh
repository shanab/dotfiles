#!/usr/bin/env bash
# Decides what the daily update run does, from the PKGBUILD and upstream. Prints key=value lines
# for $GITHUB_OUTPUT:
#   action=release tag=vX.Y.Z   a Ghostty release newer than the one built here
#   action=rebuild              Arch rebuilt its ghostty for the same release (new libraries), so
#                               this build may link libraries Arch has moved on from
#   action=none                 nothing to do, or a port for that release is already open
#   arch=<ver-rel>              Arch's ghostty now
#   check-upstream.sh [<tag>]   (a tag forces that release; needs gh, curl, jq)
set -euo pipefail
pkg=$(cd "$(dirname "$0")/.." && pwd)
field() { sed -nE "s/^$1=([^ #]*).*/\1/p" "$pkg/PKGBUILD" | head -1; }
version=$(field _version)
upstream=$(field _upstream)
archbuild=$(field _archbuild)

latest=$(gh api --paginate repos/ghostty-org/ghostty/tags --jq '.[].name' |
  grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1)
tag=${1:-$latest}
arch=$(curl -fsS https://archlinux.org/packages/extra/x86_64/ghostty/json/ | jq -r '"\(.pkgver)-\(.pkgrel)"')
echo "arch=$arch"
echo "built: $version ($upstream), Arch built alongside: $archbuild; latest release: $latest; Arch now: $arch" >&2

newer() { [[ $1 != "$2" && $(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -1) == "$1" ]]; }
if [[ $upstream != "$tag" ]] && { [[ -n ${1:-} ]] || newer "${tag#v}" "$version"; }; then
  if git ls-remote --exit-code --heads origin "ghostty-rtl/port-$tag" >/dev/null 2>&1; then
    echo "a port of $tag is already open (branch ghostty-rtl/port-$tag): waiting for it" >&2
    echo "action=none"
  else
    echo "action=release"
    echo "tag=$tag"
  fi
elif [[ $arch != "$archbuild" && ${arch%-*} == "$version" ]]; then
  echo "action=rebuild"
else
  echo "action=none"
fi
