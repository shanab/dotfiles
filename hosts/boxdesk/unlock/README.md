# boxdesk: disk unlock without the desk

boxdesk's disk is encrypted with LUKS, and every boot waits for its passphrase. These files let boxdesk boot by itself after a reboot we plan, and let Ahmed unlock it from his phone, through boxbox, after one we didn't (a power cut, a crash). Design, security and tests: homelab `docs/boxdesk-unlock-spec.md`.

| Part | How | Needs |
|---|---|---|
| Planned reboots | `boxdesk unlock-once` arms a one-time key for the next boot through Omarchy's Passwordless Login ("Next boot"). Omarchy removes it at that boot. A timer takes it back after 30 minutes if no boot comes | Omarchy 4.6 or later, the enrolment key |
| Unplanned boots | A small SSH server in the initramfs, on boxdesk's own address, port 22. Every login can only answer the passphrase prompt | `boxdesk apply unlock` with the keys |

## Commands

On boxdesk, through the `boxdesk` tool (the agents run on boxdesk itself):

| Command | Does | Needs |
|---|---|---|
| `boxdesk unlock-once` | Arm the one-time unlock. Then reboot boxbox within 30 minutes | Nothing: the polkit rule lets `shanab` start the unit |
| `boxdesk unlock-cancel` | Take it back now | Nothing |
| `boxdesk unlock-enrol` | Add the enrolment keyslot, once. Ahmed types the disk passphrase | A terminal at the desk, a sudo window |
| `boxdesk plan unlock` | Show what `apply unlock` changes: the boot keys, the host key, the HOOKS line | Nothing |
| `boxdesk apply unlock` | Snapshot (checked in the Limine menu), install the boot keys, make the boot host key once, rebuild the UKI | A sudo window |
| `boxdesk status` | The `unlock` part: armed or not, the disarm time, the enrolment, the boot SSH keys and HOOKS line, and errors | Nothing |

On boxbox, the `unlock` account (homelab `proxmox/host`): the phone logs in with its own key, and the account's forced command, the relay `boxdesk-unlock`, connects to the boot prompt with boxbox's unlock key, checking the prompt's pinned host key. Until 2026-12-19 boxai had this role (`hosts/boxai/bin/boxdesk-unlock`, in git history).

## Setup

1. **Package.** Merge, pull on boxdesk, `boxdesk apply pkgs` (sudo window). It installs `tinyssh` and these files, takes a snapshot, and rebuilds the UKI once. Without boot keys the hook adds nothing yet.
2. **Enrolment** (phase 1), at the desk: `boxdesk unlock-enrol` in a terminal, in a sudo window. Ahmed types the passphrase once. It writes `/etc/cryptsetup-keys.d/boxdesk-enrol.key` (0400) and records the slot in `/etc/boxdesk-unlock/enrolled`.
3. **Boot key** (phase 2). boxbox's unlock key is the only one: the phone reaches the boot prompt through boxbox (homelab `docs/boxdesk-consolidation-spec.md`, section 14). It's a public key, so it goes in `authorized_keys.tmpl` as it is:
   - On boxbox: the relay's public key (`~unlock/.ssh/boxdesk-boot-unlock.pub`, homelab `proxmox/host`). Commit it in `authorized_keys.tmpl`.
   - On boxdesk: pull, `boxdesk plan unlock`, then `boxdesk apply unlock` (sudo window).
   - On boxbox: pin the boot prompt's host key for the relay (homelab `proxmox/host`).

## Unlocking

- **Planned:** `boxdesk unlock-once`, then reboot boxbox within 30 minutes. boxdesk reaches its desktop by itself.
- **Unplanned, at home or away:** an SSH app on the phone (Tailscale on), `ssh unlock@boxbox`. Paste the passphrase at `boxdesk boot: disk passphrase for root`; it isn't echoed.
- **"type the passphrase at the desk":** Plymouth isn't running, so the boot asks on the console, and a remote unlock can't end that prompt.

## Files

| Repo | Installed | What |
|---|---|---|
| `arm`, `disarm`, `enrol`, `common.sh` | `/usr/lib/boxdesk-unlock/` | Root's side of `unlock-once`, `unlock-cancel` and `unlock-enrol` |
| `boxdesk-unlock-once.service`, `boxdesk-unlock-disarm.{service,timer}` | `/usr/lib/systemd/system/` | Arm; disarm, now or 30 minutes after arming |
| `50-boxdesk-unlock.rules` | `/usr/share/polkit-1/rules.d/` | `shanab` may start those two services, nothing else |
| `initcpio-install`, `initcpio-hook` | `/usr/lib/initcpio/{install,hooks}/boxdesk-unlock-ssh` | The boot SSH server: tinysshd through busybox tcpsvd, on the address and MAC recorded at build |
| `boot-unlock` | `/usr/lib/boxdesk-unlock/`, and in the image | What every boot login runs (`tinysshd -e`) |
| `zz-boxdesk-unlock.conf` | `/etc/mkinitcpio.conf.d/` | Puts `boxdesk-unlock-ssh` right before `encrypt` in Omarchy's HOOKS line |
| `authorized_keys.tmpl` | `/etc/boxdesk-unlock/authorized_keys` | The boot keys (public keys, as they are), installed by `apply unlock` |
| `boxdesk-unlock` | (run from the repo by `boxdesk`) | The commands above |
| `install.sh` | | Called by the `shanab-boxdesk` PKGBUILD |

On boxdesk, `/etc/boxdesk-unlock/` also holds `tinyssh/` (the boot host key, made once by `tinysshd-makekey`), `host_key.pub`, and `enrolled`.

## Tests

```bash
python3 hosts/boxdesk/unlock/test_unlock.py     # arm, disarm, enrol, status, apply, the hooks (busybox and dash)
```

Fakes stand in for cryptsetup, systemctl, sudo, snapper, Omarchy's commands and the network tools, so the tests touch no disk, boot image or network. Checks on boxdesk itself (spikes U4 to U6, acceptance) are in the spec, section 7.

## Undo

- **One-time unlock:** `boxdesk unlock-cancel`.
- **Enrolment:** `sudo cryptsetup luksKillSlot /dev/sda2 <KEY_SLOT from /etc/boxdesk-unlock/enrolled>`, then delete the key file and `enrolled`.
- **Boot SSH server:** remove the keys from `authorized_keys.tmpl`, then `boxdesk apply unlock`. Or drop these files from the PKGBUILD and `boxdesk apply pkgs`.
