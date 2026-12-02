#!/usr/bin/env bash
# install.sh PKGDIR: put boxdesk's unlock files into the shanab-boxdesk package
# (hosts/boxdesk/pacman/shanab-boxdesk/PKGBUILD calls it from package()).
# Homelab docs/boxdesk-unlock-spec.md, section 3.3.
set -euo pipefail
pkgdir=${1:?usage: install.sh PKGDIR}
here=$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")
lib=/usr/lib/boxdesk-unlock

install -Dm644 "$here/common.sh" "$pkgdir$lib/common.sh"
for script in arm disarm enrol boot-unlock; do
  install -Dm755 "$here/$script" "$pkgdir$lib/$script"
done
install -Dm644 "$here/initcpio-install" "$pkgdir/usr/lib/initcpio/install/boxdesk-unlock-ssh"
install -Dm644 "$here/initcpio-hook" "$pkgdir/usr/lib/initcpio/hooks/boxdesk-unlock-ssh"
install -Dm644 "$here/zz-boxdesk-unlock.conf" "$pkgdir/etc/mkinitcpio.conf.d/zz-boxdesk-unlock.conf"
for unit in boxdesk-unlock-once.service boxdesk-unlock-disarm.service boxdesk-unlock-disarm.timer; do
  install -Dm644 "$here/$unit" "$pkgdir/usr/lib/systemd/system/$unit"
done
# polkit's rules.d is 0750 root:polkitd (gid 102 on Arch); match it, or pacman warns.
install -d -m 750 -g 102 "$pkgdir/usr/share/polkit-1/rules.d"
install -m 644 "$here/50-boxdesk-unlock.rules" "$pkgdir/usr/share/polkit-1/rules.d/50-boxdesk-unlock.rules"
