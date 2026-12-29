#!/usr/bin/env bash
# install.sh PKGDIR: put these files into the shanab-boxdesk package
# (hosts/boxdesk/pacman/shanab-boxdesk/PKGBUILD calls it from package()).
set -euo pipefail
pkgdir=${1:?usage: install.sh PKGDIR}
here=$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")
for unit in tailnet-name@.service tailnet-page@.socket tailnet-page@.service; do
  install -Dm644 "$here/$unit" "$pkgdir/usr/lib/systemd/system/$unit"
done
for conf in "$here"/*.conf; do install -Dm644 "$conf" "$pkgdir/usr/lib/boxdesk-names/$(basename "$conf")"; done
install -Dm755 "$here/boxdesk-names" "$pkgdir/usr/bin/boxdesk-names"
