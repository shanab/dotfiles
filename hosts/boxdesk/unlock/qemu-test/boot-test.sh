#!/usr/bin/env bash
# boot-test.sh: on a Linux machine with QEMU (first run on boxai), boot boxdesk's kernel with build-image.sh's initramfs in QEMU
# (software emulation) on a throwaway LUKS disk, and unlock it through the boot SSH server.
# Works in /tmp/bx-unlock-qemu only: test.img, vmlinuz, host_key.pub, rootfs/ (the image's
# tree), client and unlisted (throwaway keys). The guest's port 22 is forwarded to 127.0.0.1
# only, and the guest has no other network (restrict=on). Needs sudo once, for the LUKS
# mapping that fills the test disk. UNLOCK_TTY=1 unlocks through a terminal, as boxdesk-unlock does.
# Run inside: nix shell nixpkgs#qemu_kvm nixpkgs#btrfs-progs
set -euo pipefail
Q=/tmp/bx-unlock-qemu
cd "$Q"
QEMU=${QEMU:-qemu-system-x86_64}
PORT=22922
PARTUUID=0b5e9f6a-7c1d-4e2f-9a3b-5c6d7e8f9a0b
PASS=bx-unlock-test-only
# shellcheck source=/dev/null  # IFACE_MAC, ADDRESS, GATEWAY, recorded from boxdesk
. rootfs/etc/boxdesk-unlock/net
GUEST=${ADDRESS%/*}
NET=${ADDRESS%.*}.0/${ADDRESS#*/}
fail() { echo "FAIL: $*"; exit 1; }

# The real root: the initramfs's own tree (busybox and its libraries) and a test init that
# reports what the boot SSH hook left behind, then powers off.
if [[ ! -s disk.img ]]; then
  cat >rootfs/sbin/bx-test-init <<'EOF'
#!/usr/bin/ash
echo "BX-REAL-ROOT reached"
echo "BX-ADDR: $(ip -4 -o addr show scope global | wc -l) global IPv4 addresses"
n=0; for p in /proc/[0-9]*; do [ "$(cat $p/comm 2>/dev/null)" = tinysshd ] && n=$((n+1)); [ "$(cat $p/comm 2>/dev/null)" = tcpsvd ] && n=$((n+1)); done
echo "BX-SSH: $n tinysshd/tcpsvd processes"
echo "BX-LOG:"; cat /run/boxdesk-unlock-ssh.log
echo o >/proc/sysrq-trigger
sleep 10
EOF
  chmod 755 rootfs/sbin/bx-test-init
  rm -f root.img part.img
  # btrfs, as on boxdesk: the image's fsck hook carries only fsck.btrfs
  truncate -s 300M root.img
  mkfs.btrfs -q --rootdir rootfs root.img
  printf '%s' "$PASS" >pass
  truncate -s 340M part.img
  cryptsetup luksFormat --type luks2 --batch-mode --pbkdf pbkdf2 --pbkdf-force-iterations 1000 --key-file pass part.img
  sudo cryptsetup open --key-file pass part.img bx-unlock-testroot
  sudo dd if=root.img of=/dev/mapper/bx-unlock-testroot bs=4M status=none conv=fsync
  sudo cryptsetup close bx-unlock-testroot
  truncate -s 344M disk.img
  printf 'label: gpt\nstart=2048, size=696320, uuid=%s\n' "$PARTUUID" | sfdisk -q disk.img
  dd if=part.img of=disk.img bs=1M seek=1 conv=notrunc status=none
  rm -f root.img part.img
fi

SSH=(ssh -F /dev/null -p "$PORT" -o IdentitiesOnly=yes -o HostKeyAlias=boxdesk-boot
  -o UserKnownHostsFile="$Q/known" -o StrictHostKeyChecking=yes -o ConnectTimeout=5 -o BatchMode=yes)
printf 'boxdesk-boot %s\n' "$(cut -d' ' -f1,2 host_key.pub)" >known

rm -f serial.log qemu.pid
"$QEMU" -machine q35 -accel tcg -cpu max -m 1536 -smp 2 -display none -no-reboot \
  -serial file:serial.log -monitor none -daemonize -pidfile qemu.pid \
  -kernel vmlinuz -initrd test.img \
  -append "cryptdevice=PARTUUID=$PARTUUID:root:allow-discards,no-read-workqueue root=/dev/mapper/root rw init=/sbin/bx-test-init quiet splash console=ttyS0" \
  -device virtio-scsi-pci,id=scsi0 -drive file=disk.img,if=none,id=d0,format=raw -device scsi-hd,drive=d0 \
  -netdev "user,id=n0,net=$NET,host=$GATEWAY,restrict=on,hostfwd=tcp:127.0.0.1:$PORT-$GUEST:22" \
  -device "virtio-net-pci,netdev=n0,mac=$IFACE_MAC"
trap 'kill "$(cat qemu.pid 2>/dev/null)" 2>/dev/null || true' EXIT
echo "qemu $(cat qemu.pid) started $(date +%T)"

seen=""
for _ in $(seq 180); do
  seen=$(ssh-keyscan -T 3 -p "$PORT" -t ed25519 127.0.0.1 2>/dev/null | awk '!/^#/ { print $2, $3; exit }') || true
  [[ -n $seen ]] && break
  sleep 2
done
[[ -n $seen ]] || { tail -30 serial.log; fail "the boot SSH server never answered"; }
echo "PASS: boot SSH server answers $(date +%T)"
[[ $seen == "$(cut -d' ' -f1,2 host_key.pub)" ]] || fail "unexpected host key: $seen"
echo "PASS: host key is the boot prompt's own"

# Acceptance 5: what an unlock key can't do
if "${SSH[@]}" -i unlisted -T root@127.0.0.1 </dev/null >out.unlisted 2>&1; then fail "an unlisted key got in"; fi
grep -q 'Permission denied' out.unlisted && echo "PASS: unlisted key refused"
if "${SSH[@]}" -i client root@127.0.0.1 'cat /etc/passwd' </dev/null >out.exec 2>&1; then fail "exec request ran: $(cat out.exec)"; fi
grep -q 'root:x' out.exec && fail "exec request ran a command"
echo "PASS: exec request refused ($(tr '\n' ' ' <out.exec | cut -c1-80))"
if "${SSH[@]}" -i client -W 127.0.0.1:22 root@127.0.0.1 </dev/null >out.fwd 2>&1; then fail "forwarding worked"; fi
echo "PASS: forwarding refused ($(tr '\n' ' ' <out.fwd | cut -c1-80))"
"${SSH[@]}" -i client -T root@127.0.0.1 <<<"wrong passphrase" >out.wrong 2>&1 || true
grep -q 'not unlocked' out.wrong && echo "PASS: wrong passphrase: $(grep 'boxdesk boot' out.wrong | tail -1)"

# The unlock itself
if [[ -n ${UNLOCK_TTY:-} ]]; then   # as boxdesk-unlock does: a terminal, no echo
  { sleep 3; printf '%s\r' "$PASS"; sleep 5; } | "${SSH[@]}" -i client -tt root@127.0.0.1 >out.unlock 2>&1 || true
else
  "${SSH[@]}" -i client -T root@127.0.0.1 <<<"$PASS" >out.unlock 2>&1 || true
fi
tr -d '\r' <out.unlock
grep -q "$PASS" out.unlock && fail "the passphrase was echoed"
grep -q 'unlocked; boxdesk is booting' out.unlock && echo "PASS: unlocked over SSH $(date +%T)" || echo "WARN: no 'unlocked' line from the session"

for _ in $(seq 120); do
  grep -q 'BX-SSH:' serial.log && break
  sleep 1
done
grep -E 'BX-|ERROR|emergency' serial.log || true
grep -q 'BX-REAL-ROOT reached' serial.log || fail "the boot didn't reach the real root"
grep -q 'BX-ADDR: 0 global' serial.log || fail "the boot address is still up in the real root"
grep -q 'BX-SSH: 0 ' serial.log || fail "the boot SSH server still runs in the real root"
echo "PASS: real root reached; address and SSH server gone"
