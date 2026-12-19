# Boot test of the boot SSH server, without rebooting boxdesk

`build-image.sh` builds a test initramfs on boxdesk with this checkout's hook. `boot-test.sh` boots it on another Linux machine in QEMU (it ran on boxai, retired 2026-12-19), with boxdesk's kernel, on a throwaway LUKS disk. It checks:

- the boot SSH server answers with its own host key;
- an unlisted key, an `exec` request and forwarding are refused;
- a wrong passphrase doesn't open the disk;
- the right one does, and the `encrypt` hook carries on to the real root;
- in the real root, the boot address and the SSH server are gone.

Use it after changing the hook, and after an Omarchy update that changes the initramfs (spec U5 and U6). First run, 2026-12-02 on Omarchy 4.5: all checks passed, with and without a terminal.

```bash
# on the QEMU machine: throwaway keys
mkdir -m 700 /tmp/bx-unlock-qemu && cd /tmp/bx-unlock-qemu
ssh-keygen -q -t ed25519 -N '' -f client && ssh-keygen -q -t ed25519 -N '' -f unlisted
# copy hosts/boxdesk/unlock to boxdesk's /tmp/bx-unlock-in, then on boxdesk:
TEST_PUB="$(cat client.pub)" bash /tmp/bx-unlock-in/qemu-test/build-image.sh
# back on the QEMU machine: test.img, host_key.pub, the kernel, and the image's tree
ssh boxdesk cat /tmp/bx-unlock-test/test.img >test.img
ssh boxdesk cat /tmp/bx-unlock-test/host_key.pub >host_key.pub
ssh boxdesk 'cat /usr/lib/modules/$(uname -r)/vmlinuz' >vmlinuz
mkdir rootfs && ssh boxdesk 'cd /tmp && rm -rf x && mkdir x && cd x && lsinitcpio -x ../bx-unlock-test/test.img && tar -cf - .' | tar -C rootfs -xf -
nix shell nixpkgs#qemu_kvm nixpkgs#btrfs-progs -c bash /path/to/qemu-test/boot-test.sh
# afterwards
rm -rf /tmp/bx-unlock-qemu; ssh boxdesk 'rm -rf /tmp/bx-unlock-test /tmp/bx-unlock-in /tmp/x'
```

Omarchy's firewall rate-limits SSH to boxdesk (`ufw limit 22/tcp`, from `omarchy-setup-security-sshd`): keep to a few connections a minute.
