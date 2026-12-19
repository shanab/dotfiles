#!/usr/bin/env bash
# build-image.sh: on boxdesk, as shanab, build a test initramfs with this checkout's
# boxdesk-unlock-ssh hook into /tmp/bx-unlock-test. No sudo; nothing outside /tmp changes.
# Then run boot-test.sh on a Linux machine with QEMU (it first ran on boxai), with the image, the tree and boxdesk's kernel. See README.md.
#
#   /tmp/bx-unlock-in   a copy of hosts/boxdesk/unlock (this directory's parent)
#   TEST_PUB            a throwaway ed25519 public key for the test

set -euo pipefail
T=/tmp/bx-unlock-test
rm -rf "$T"
mkdir -m 700 "$T"
mkdir -p "$T"/{lib,etc,initcpio/hooks,initcpio/install,pkg,src}
cd "$T"
cp -a /tmp/bx-unlock-in/. src/

# tinyssh from the package pacman's sync database names, checked against its sha256
desc=$(bsdtar -xOf /var/lib/pacman/sync/extra.db 'tinyssh-[0-9]*/desc' 2>/dev/null || tar -xOf /var/lib/pacman/sync/extra.db --wildcards 'tinyssh-[0-9]*/desc')
file=$(awk '/^%FILENAME%$/ { getline; print }' <<<"$desc")
sum=$(awk '/^%SHA256SUM%$/ { getline; print }' <<<"$desc")
# shellcheck disable=SC2016  # pacman's own $repo and $arch, replaced here
server=$(awk -F' *= *' '/^Server/ { print $2; exit }' /etc/pacman.d/mirrorlist | sed 's/\$repo/extra/; s/\$arch/x86_64/')
echo "tinyssh: $file from $server"
curl -fsSL -o "$file" "$server/$file"
echo "$sum  $file" | sha256sum -c -
bsdtar -xf "$file" -C pkg
export PATH="$T/pkg/usr/bin:$PATH"

install -m 644 src/initcpio-install initcpio/install/boxdesk-unlock-ssh
install -m 644 src/initcpio-hook initcpio/hooks/boxdesk-unlock-ssh
install -m 755 src/boot-unlock lib/boot-unlock
printf '%s\n' "$TEST_PUB" >etc/authorized_keys
tinysshd-makekey etc/tinyssh >/dev/null
tinysshd-printkey etc/tinyssh >host_key.pub

# The configuration mkinitcpio composes from /etc (conf, then drop-ins by name), plus ours
{
  cat /etc/mkinitcpio.conf
  while IFS= read -r -d '' f; do cat "/etc/mkinitcpio.conf.d/$f"; done < <(
    LC_ALL=C.UTF-8 find /etc/mkinitcpio.conf.d -maxdepth 1 -xtype f -name '*.conf' -printf '%f\0' | LC_ALL=C.UTF-8 sort -zVu)
  cat src/zz-boxdesk-unlock.conf
} >mkinitcpio.conf

BOXDESK_UNLOCK_ETC="$T/etc" BOXDESK_UNLOCK_LIB="$T/lib" BOXDESK_UNLOCK_TINYSSHD="$T/pkg/usr/bin/tinysshd" \
  mkinitcpio -c "$T/mkinitcpio.conf" -D "$T/initcpio" -D /etc/initcpio -D /usr/lib/initcpio \
  -k "$(uname -r)" -g "$T/test.img" >build.log 2>&1 || echo "mkinitcpio exit $?"
grep -E 'Running build hook: \[.*(boxdesk|encrypt|plymouth)|WARNING|ERROR|boxdesk-unlock-ssh|Image generation' build.log | sed "s|$T|\$T|g"

echo "--- files"
lsinitcpio test.img | grep -E 'tinysshd|boxdesk-unlock|authorized_keys|etc/passwd$|usr/bin/(busybox|tcpsvd|ip|cryptsetup|plymouth)$|hooks/(boxdesk|encrypt|plymouth)' | sort
echo "--- busybox applets"
mkdir x && (cd x && lsinitcpio -x ../test.img 2>/dev/null) && x/usr/bin/busybox --list | grep -xE 'tcpsvd|ip|kill|mount|umount|grep|cat' | paste -sd' '
echo "--- run hooks"; grep -E '^(EARLY|LATE|CLEANUP)?HOOKS=' x/config
echo "--- net"; cat x/etc/boxdesk-unlock/net
echo "--- passwd"; cat x/etc/passwd
echo "--- modules (net)"; find x/usr/lib/modules -name 'virtio_net*' -o -name 'net_failover*' | sed 's|.*/||'
find x/root/.ssh x/etc/boxdesk-unlock/tinyssh -printf "%m %p\n"
rm -rf x
ls -l test.img /usr/lib/modules/"$(uname -r)"/vmlinuz
