#!/usr/bin/env bash
# build.sh then test.sh in a throwaway archlinux:base-devel container (docker or podman), on the
# working tree: what CI runs, for the Claude port job or a person on a big machine. Not on boxdesk:
# the build needs about 8 GB. Exits non-zero if the build, a unit test or the render test fails.
#   local-check.sh [<out-dir>]     (default: render-test/ in the package folder)
set -euo pipefail
pkg=$(cd "$(dirname "$0")/.." && pwd)
repo=$(git -C "$pkg" rev-parse --show-toplevel)
rel=${pkg#"$repo"/}
out=${1:-$pkg/render-test}
mkdir -p "$out"
engine=$(command -v docker || command -v podman) || { echo "needs docker or podman" >&2; exit 1; }
"$engine" run --rm -v "$repo:/repo" -v "$(cd "$out" && pwd):/out" -w /repo \
  docker.io/library/archlinux:base-devel \
  bash -c "bash '$rel/ci/build.sh' && bash '$rel/ci/test.sh' /out; s=\$?; chown -R $(id -u):$(id -g) /repo/'$rel' /out; exit \$s"
