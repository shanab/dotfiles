#!/usr/bin/env bash
# Points the PKGBUILD at a new Ghostty release, or bumps it for a rebuild, and checks the patches
# still apply. Runs anywhere with bash, curl, jq, patch and python3.
#   update.sh release <tag> <arch-ver>   _upstream=<tag>, pkgver=<version>.rtl, pkgrel=1, the Zig
#                                        the release asks for, checksums
#   update.sh rebuild <arch-ver>         pkgrel+1 (Arch rebuilt ghostty against new libraries)
# Exit 0: done and the patches apply. Exit 3: the PKGBUILD is updated but the patches (or the Zig
# the release needs) don't fit: a port is needed. Other non-zero: something else broke.
set -euo pipefail
pkg=$(cd "$(dirname "$0")/.." && pwd)
mode=$1

set_field() { # set_field name value: replace NAME=old (keeping a trailing comment)
  python3 - "$pkg/PKGBUILD" "$1" "$2" <<'PY'
import re, sys
path, name, value = sys.argv[1:]
s = open(path).read()
s, n = re.subn(rf"^{re.escape(name)}=[^ #\n]*", f"{name}={value}", s, count=1, flags=re.M)
assert n == 1, f"{name}= not found in PKGBUILD"
open(path, "w").write(s)
PY
}
set_sum() { # set_sum index sha: the index-th entry (from 0) of sha256sums
  python3 - "$pkg/PKGBUILD" "$1" "$2" <<'PY'
import re, sys
path, idx, sha = sys.argv[1], int(sys.argv[2]), sys.argv[3]
s = open(path).read()
m = re.search(r"^sha256sums=\(\n(.*?)^\)", s, flags=re.M | re.S)
lines = m.group(1).splitlines(keepends=True)
lines[idx] = re.sub(r"'[0-9a-f]{64}'", f"'{sha}'", lines[idx])
s = s[: m.start(1)] + "".join(lines) + s[m.end(1) :]
open(path, "w").write(s)
PY
}

case $mode in
  rebuild)
    rel=$(sed -nE 's/^pkgrel=([0-9]+).*/\1/p' "$pkg/PKGBUILD")
    set_field pkgrel $((rel + 1))
    set_field _archbuild "$2"
    echo "rebuild: pkgrel $rel -> $((rel + 1)), alongside Arch's ghostty $2"
    exit 0
    ;;
  release) tag=$2 arch=$3 ;;
  *) echo "usage: update.sh release <tag> <arch-ver> | rebuild <arch-ver>" >&2; exit 2 ;;
esac

version=${tag#v}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl -fsSL -o "$work/src.tar.gz" "https://github.com/ghostty-org/ghostty/archive/$tag.tar.gz"
src_sum=$(sha256sum "$work/src.tar.gz" | cut -d' ' -f1)
tar -xzf "$work/src.tar.gz" -C "$work"
src="$work/ghostty-$version"

set_field _version "$version"
set_field _upstream "$tag"
set_field pkgver "$version.rtl"
set_field pkgrel 1
set_field _archbuild "$arch"
set_sum 0 "$src_sum"
echo "release: $tag (source $src_sum)"

status=0
zig=$(sed -nE 's/.*\.minimum_zig_version = "([^"]+)".*/\1/p' "$src/build.zig.zon")
zig_sum=$(curl -fsS https://ziglang.org/download/index.json |
  jq -r --arg v "$zig" '.[$v]["x86_64-linux"] | select(.tarball == "https://ziglang.org/download/\($v)/zig-x86_64-linux-\($v).tar.xz") | .shasum')
if [[ -n $zig_sum ]]; then
  set_field _zigver "$zig"
  set_sum 2 "$zig_sum"
  echo "zig: $zig"
else
  echo "zig: $tag asks for Zig '$zig', which isn't a release ziglang.org lists in the expected form" >&2
  status=3
fi

# The patches, in the order prepare() applies them.
mapfile -t patches < <(bash -c 'source "$1/PKGBUILD" >/dev/null 2>&1; printf "%s\n" build-data-llvm.patch "${_patches[@]}"' _ "$pkg")
for p in "${patches[@]}"; do
  if ! patch -d "$src" -Np1 --forward --no-backup-if-mismatch -i "$pkg/$p" >"$work/patch.log" 2>&1; then
    echo "patch: $p does not apply to $tag:" >&2
    cat "$work/patch.log" >&2
    status=3
    break
  fi
  echo "patch: $p applies"
done
exit $status
