#!/usr/bin/env bash
# Arabic render test: opens the installed Ghostty in a headless X server (Xvfb, software OpenGL),
# prints cases.sh, takes a screenshot and has check.py compare what is drawn with expected.txt.
# It uses the fonts and the Arabic font mapping boxdesk uses (linux/ghostty/linux.conf).
#
#   render-test.sh <out-dir> [--expect-fail]
#
# --expect-fail is for stock Ghostty: the run must fail, which proves the test can tell broken
# Arabic from working Arabic. Needs: ghostty, xorg-server-xvfb, imagemagick, python, mesa,
# ttf-jetbrains-mono, ttf-cascadia-code. Leaves screen.png and the checker's report in <out-dir>.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../../../.." && pwd)
out=$(mkdir -p "$1" && cd "$1" && pwd)
expect_fail=${2:-}

conf="$out/ghostty.conf"
cat >"$conf" <<'EOF'
font-family = JetBrains Mono
font-size = 20
background = 000000
foreground = ffffff
cursor-color = 000000
cursor-style-blink = false
window-padding-x = 0
window-padding-y = 0
window-padding-balance = false
window-decoration = none
window-width = 60
window-height = 24
gtk-single-instance = false
confirm-close-surface = false
shell-integration = none
EOF
# The same Arabic font mapping as boxdesk's own config.
grep '^font-codepoint-map' "$repo/linux/ghostty/linux.conf" >>"$conf"

display=:${TEST_DISPLAY:-99}
Xvfb "$display" -screen 0 1600x1000x24 -nolisten tcp >"$out/xvfb.log" 2>&1 &
xvfb=$!
ghostty_pid=
cleanup() {
  [[ -n $ghostty_pid ]] && kill "$ghostty_pid" 2>/dev/null
  kill "$xvfb" 2>/dev/null
  wait 2>/dev/null || true
}
trap cleanup EXIT

export DISPLAY=$display GDK_BACKEND=x11 LIBGL_ALWAYS_SOFTWARE=1 CASES_DONE="$out/cases-done"
rm -f "$CASES_DONE"
for _ in $(seq 50); do xdpyinfo >/dev/null 2>&1 && break; sleep 0.2; done

ghostty --config-default-files=false --config-file="$conf" -e bash "$here/cases.sh" \
  >"$out/ghostty.log" 2>&1 &
ghostty_pid=$!

for _ in $(seq 120); do [[ -e $CASES_DONE ]] && break; sleep 0.5; done
if [[ ! -e $CASES_DONE ]]; then
  echo "Ghostty never drew the cases; its log:" >&2
  tail -40 "$out/ghostty.log" >&2
  exit 1
fi
sleep 3 # let the last frame reach the screen

import -window root -depth 8 "$out/screen.ppm"
magick "$out/screen.ppm" "$out/screen.png"

status=0
python3 -I "$here/check.py" "$out/screen.ppm" "$here/expected.txt" | tee "$out/report.txt" || status=$?
rm -f "$out/screen.ppm"

if [[ $expect_fail == --expect-fail ]]; then
  if [[ $status -eq 0 ]]; then
    echo "FAIL: stock Ghostty passed the Arabic test, so the test can't see broken Arabic" >&2
    exit 1
  fi
  echo "ok: stock Ghostty fails the Arabic test, as it should"
  exit 0
fi
exit "$status"
