# boxdesk: disk unlock without the desk

boxdesk's disk is encrypted with LUKS, and every boot waits for its passphrase. These files let boxdesk boot by itself after a reboot we plan, and let Ahmed unlock it from his phone after one we didn't (a power cut, a crash). Design, security and tests: homelab `docs/boxdesk-unlock-spec.md`.

| Part | How | Needs |
|---|---|---|
| Planned reboots | `boxdesk unlock-once` arms a one-time key for the next boot through Omarchy's Passwordless Login ("Next boot"). Omarchy removes it at that boot. A timer takes it back after 30 minutes if no boot comes | Omarchy 4.6 or later, the enrolment key |
| Unplanned boots | A small SSH server in the initramfs, on boxdesk's own address, port 22. Every login can only answer the passphrase prompt | `boxdesk apply unlock` with the keys |

## Commands

On boxdesk, through the `boxdesk` tool (agents run them over SSH from boxai):

| Command | Does | Needs |
|---|---|---|
| `boxdesk unlock-once` | Arm the one-time unlock. Then reboot boxbox within 30 minutes | Nothing: the polkit rule lets `shanab` start the unit |
| `boxdesk unlock-cancel` | Take it back now | Nothing |
| `boxdesk unlock-enrol` | Add the enrolment keyslot, once. Ahmed types the disk passphrase | A terminal at the desk, a sudo window |
| `boxdesk plan unlock` | Show what `apply unlock` changes: the boot keys, the host key, the HOOKS line | Nothing |
| `boxdesk apply unlock` | Snapshot (checked in the Limine menu), install the boot keys, make the boot host key once, rebuild the UKI | A sudo window |
| `boxdesk status` | The `unlock` part: armed or not, the disarm time, the enrolment, the boot SSH keys and HOOKS line, and errors | Nothing |

On boxai, `boxdesk-unlock` (Ahmed runs it from the phone's Tailscale SSH session):

| Command | Does |
|---|---|
| `boxdesk-unlock` | Checks that the boot prompt (its pinned host key) answers on boxdesk's address, then connects. Type the passphrase there |
| `boxdesk-unlock trust` | Pins the boot prompt's host key, read from boxdesk over the normal SSH connection. Again after a new host key |
| `boxdesk-unlock key` | Prints boxai's unlock key, made the first time |

## Setup

1. **Package.** Merge, pull on boxdesk, `boxdesk apply pkgs` (sudo window). It installs `tinyssh` and these files, takes a snapshot, and rebuilds the UKI once. Without boot keys the hook adds nothing yet.
2. **Enrolment** (phase 1), at the desk: `boxdesk unlock-enrol` in a terminal, in a sudo window. Ahmed types the passphrase once. It writes `/etc/cryptsetup-keys.d/boxdesk-enrol.key` (0400) and records the slot in `/etc/boxdesk-unlock/enrolled`.
3. **Boot keys** (phase 2). Public keys, so they go in `authorized_keys.tmpl` as they are, like `hosts/boxai/ssh/authorized_keys.tmpl`:
   - On boxai: `boxdesk-unlock key` prints boxai's key.
   - In Termux on the phone: `pkg install openssh`, then `ssh-keygen -t ed25519 -f ~/.ssh/boxdesk-boot`. Its key is `~/.ssh/boxdesk-boot.pub`.
   - Commit both lines in `authorized_keys.tmpl`. On boxdesk: pull, `boxdesk plan unlock`, then `boxdesk apply unlock` (sudo window).
   - On boxai: `boxai apply private` (adds `Host boxdesk-boot` to `~/.ssh/config`), then `boxdesk-unlock trust`.
4. **Termux at home.** Add this to `~/.ssh/config`, with boxdesk's address from homelab `boxai/private.env`. Then add the line `boxdesk-unlock trust` wrote on boxai (`~/.ssh/known_hosts.boxdesk-boot`) to Termux's `~/.ssh/known_hosts.boxdesk-boot`.

   ```
   Host boxdesk-boot
       HostName <boxdesk's address>
       User root
       IdentityFile ~/.ssh/boxdesk-boot
       IdentitiesOnly yes
       HostKeyAlias boxdesk-boot
       UserKnownHostsFile ~/.ssh/known_hosts.boxdesk-boot
       StrictHostKeyChecking yes
       RequestTTY yes
   ```

## Unlocking

- **Planned:** `boxdesk unlock-once`, then reboot boxbox within 30 minutes. boxdesk reaches its desktop by itself.
- **At home:** `ssh boxdesk-boot` in Termux. Paste the passphrase at `boxdesk boot: disk passphrase for root`.
- **Away:** Tailscale SSH to boxai, then `boxdesk-unlock`.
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
| `../../boxai/bin/boxdesk-unlock` | `~/.local/bin` on boxai (`nix/boxai/unlock.nix`) | boxai's side |

On boxdesk, `/etc/boxdesk-unlock/` also holds `tinyssh/` (the boot host key, made once by `tinysshd-makekey`), `host_key.pub`, and `enrolled`.

## Tests

```bash
python3 hosts/boxdesk/unlock/test_unlock.py     # arm, disarm, enrol, status, apply, the hooks (busybox and dash)
python3 hosts/boxai/bin/test_boxdesk_unlock.py  # boxai's side
```

Fakes stand in for cryptsetup, systemctl, sudo, snapper, Omarchy's commands and the network tools, so the tests touch no disk, boot image or network. Checks on boxdesk itself (spikes U4 to U6, acceptance) are in the spec, section 7.

## Undo

- **One-time unlock:** `boxdesk unlock-cancel`.
- **Enrolment:** `sudo cryptsetup luksKillSlot /dev/sda2 <KEY_SLOT from /etc/boxdesk-unlock/enrolled>`, then delete the key file and `enrolled`.
- **Boot SSH server:** remove the keys from `authorized_keys.tmpl`, then `boxdesk apply unlock`. Or drop these files from the PKGBUILD and `boxdesk apply pkgs`.
